use crate::caja_db::dia_cerrado;
use crate::codigo_db::{self, MENSAJE_CODIGO_INVALIDO};
use crate::db;
use crate::dinero::{centavos, desde_centavos};
use crate::errores::Error;
use crate::estadisticas_db;
use crate::fecha;
use crate::py_util::{campo as py_campo, python_str_valor};
use crate::stock;
use crate::venta_dominio::{
    self, AVISO_CUENTA, CamposVenta, MENSAJE_DIA_CERRADO, MENSAJE_PLAZO, Pago, Renglon, Venta,
};
use crate::ventas::{self, totales};
use pyo3::exceptions::PyKeyError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use rusqlite::types::Value;
use rusqlite::{OptionalExtension, Row, Transaction};

const COLUMNAS: &str = "id, fecha, hora, total, detalle, descuento_global, recargo, \
    monto_recibido, vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos";

struct FilaCruda {
    valores: Vec<Value>,
}

fn fila_cruda(fila: &Row<'_>) -> rusqlite::Result<FilaCruda> {
    let mut valores = Vec::with_capacity(14);
    for indice in 1..=14 {
        valores.push(fila.get::<_, Value>(indice)?);
    }
    Ok(FilaCruda { valores })
}

fn valor_a_texto(valor: Value) -> Result<Option<String>, Error> {
    match valor {
        Value::Null => Ok(None),
        Value::Text(texto) => Ok(Some(texto)),
        Value::Blob(bytes) => std::str::from_utf8(&bytes)
            .map(|texto| Some(texto.to_string()))
            .map_err(|error| Error::Negocio(format!("utf-8: {error}"))),
        Value::Integer(valor) => Ok(Some(valor.to_string())),
        Value::Real(valor) => Ok(Some(valor.to_string())),
    }
}

fn campos_de_fila(id: i64, cruda: FilaCruda) -> Result<CamposVenta, Error> {
    let mut valores = cruda.valores.into_iter();
    let mut siguiente = || valor_a_texto(valores.next().unwrap_or(Value::Null));
    Ok(CamposVenta {
        id: Some(id),
        fecha: siguiente()?.unwrap_or_default(),
        hora: siguiente()?,
        total: siguiente()?,
        detalle: siguiente()?,
        descuento_global: siguiente()?,
        recargo: siguiente()?,
        monto_recibido: siguiente()?,
        vuelto: siguiente()?,
        estado: siguiente()?,
        medio_pago: siguiente()?,
        datos_pago: siguiente()?,
        usuario: siguiente()?,
        cliente: siguiente()?,
        pagos: siguiente()?,
    })
}

pub fn fila_venta(tx: &Transaction<'_>, identificador: &str) -> Result<Option<Venta>, Error> {
    fila_venta_con(tx, identificador, false)
}

pub fn fila_venta_con(
    tx: &Transaction<'_>,
    identificador: &str,
    permitir_duplicados: bool,
) -> Result<Option<Venta>, Error> {
    let texto = identificador.trim();
    if !texto.is_empty() && texto.chars().all(|c| c.is_ascii_digit()) {
        let id = texto.parse::<i64>().ok();
        let Some(id) = id else {
            return Ok(None);
        };
        let sql = format!("SELECT {COLUMNAS} FROM ventas WHERE id = ?");
        let fila = tx
            .query_row(&sql, [id], |fila| {
                let id = fila.get::<_, i64>(0)?;
                Ok((id, fila_cruda(fila)?))
            })
            .optional()
            .map_err(db::error_sqlite)?;
        return match fila {
            Some((id, cruda)) => {
                let campos = campos_de_fila(id, cruda)?;
                Ok(Some(
                    Venta::desde_campos(campos).map_err(Error::Validacion)?,
                ))
            }
            None => Ok(None),
        };
    }
    let Some((fecha, hora)) = texto.split_once(' ') else {
        return Ok(None);
    };
    let sql =
        format!("SELECT {COLUMNAS} FROM ventas WHERE fecha = ? AND hora = ? ORDER BY id LIMIT 2");
    let mut sentencia = tx.prepare(&sql).map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map([fecha, hora], |fila| {
            let id = fila.get::<_, i64>(0)?;
            Ok((id, fila_cruda(fila)?))
        })
        .map_err(db::error_sqlite)?;
    let mut ventas = Vec::new();
    for fila in filas {
        let (id, cruda) = fila.map_err(db::error_sqlite)?;
        let campos = campos_de_fila(id, cruda)?;
        ventas.push(Venta::desde_campos(campos).map_err(Error::Validacion)?);
    }
    if ventas.len() > 1 && !permitir_duplicados {
        return Err(Error::Validacion(
            "Hay varias ventas con esa hora. Elegí el ticket en el historial.".to_string(),
        ));
    }
    Ok(ventas.into_iter().next())
}

fn formatear_dos_decimales(valor: f64) -> String {
    format!("{valor:.2}")
}

fn formatear_general(valor: f64) -> String {
    if valor == 0.0 {
        return "0".to_string();
    }
    if valor.fract() == 0.0 && valor.abs() < 1e15 {
        return format!("{valor:.0}");
    }
    format!("{valor}")
}

pub struct DatosCobro {
    pub fecha_iso: String,
    pub hora: String,
    pub lineas: Vec<(String, String, f64, f64, f64, f64)>,
    pub descuento_global: f64,
    pub recargo: f64,
    pub usuario: String,
    pub cliente: String,
    pub medio_pago: String,
    pub datos_pago: String,
    pub monto_recibido: f64,
    pub pagos: Vec<(String, f64, String, f64)>,
    pub motivo: String,
}

pub struct ResultadoCobro {
    pub id_venta: i64,
    pub total: f64,
    pub detalle: String,
    pub descuento_global: f64,
    pub recargo: f64,
    pub monto_recibido: f64,
    pub vuelto: f64,
    pub estado: String,
    pub medio_pago: String,
    pub datos_pago: String,
    pub usuario: String,
    pub cliente: String,
    pub pagos: String,
    pub hubo_salidas: bool,
}

struct VentaCalculada {
    total: f64,
    detalle: String,
    descuento_global: f64,
    recargo: f64,
    monto_recibido: f64,
    vuelto: f64,
    estado: String,
    medio_pago: String,
    datos_pago: String,
    usuario: String,
    cliente: String,
    pagos: String,
    renglones: Vec<Renglon>,
}

const MEDIOS_ADMITIDOS: [&str; 3] = ["efectivo", "mercadopago", "transferencia"];

#[pyfunction]
pub fn venta_medios_admitidos() -> Vec<&'static str> {
    MEDIOS_ADMITIDOS.to_vec()
}

fn calcular_venta(mut datos: DatosCobro) -> Result<VentaCalculada, Error> {
    datos.medio_pago = datos.medio_pago.trim().to_lowercase();
    for (medio, _, _, _) in &mut datos.pagos {
        *medio = medio.trim().to_lowercase();
    }
    if datos.lineas.is_empty() {
        return Err(Error::Validacion(
            "No hay productos en la lista de venta.".to_string(),
        ));
    }
    let pagos_fiado = datos
        .pagos
        .iter()
        .any(|(medio, _, _, _)| venta_dominio::es_fiado(medio));
    if venta_dominio::requiere_cuenta(&datos.medio_pago, &[])
        || (pagos_fiado && !datos.pagos.is_empty())
    {
        return Err(Error::Validacion(AVISO_CUENTA.to_string()));
    }
    let permitido = |medio: &str| MEDIOS_ADMITIDOS.contains(&medio);
    if datos.pagos.len() > 1
        || (!datos.medio_pago.is_empty() && !permitido(&datos.medio_pago))
        || datos.pagos.first().is_some_and(|(medio, _, _, _)| {
            !permitido(medio) || (!datos.medio_pago.is_empty() && datos.medio_pago != *medio)
        })
    {
        return Err(Error::Validacion(
            "La edición libre solo admite un cobro en efectivo, Mercado Pago o transferencia."
                .to_string(),
        ));
    }
    let renglones: Vec<Renglon> = datos
        .lineas
        .iter()
        .map(|(codigo, nombre, cantidad, precio, alicuota, descuento)| {
            Renglon::nuevo(
                codigo.clone(),
                nombre.clone(),
                *cantidad,
                *precio,
                *alicuota,
                *descuento,
            )
        })
        .collect();
    let lineas_totales: Vec<(f64, f64, f64)> = renglones
        .iter()
        .map(|renglon| (renglon.precio_unitario, renglon.cantidad, renglon.descuento))
        .collect();
    let total = totales(lineas_totales, datos.descuento_global, datos.recargo).3;
    if !total.is_finite() || !datos.monto_recibido.is_finite() {
        return Err(Error::Validacion(
            "El monto del cobro no es válido.".to_string(),
        ));
    }
    let mut monto_recibido = datos.monto_recibido;
    let mut medio_pago = datos.medio_pago.clone();
    let mut datos_pago = datos.datos_pago.clone();
    let mut pagos = Vec::new();
    if let Some((medio, importe, datos_pago_pago, recibido)) = datos.pagos.first() {
        let pago = Pago::nuevo(medio.clone(), *importe, datos_pago_pago.clone(), *recibido)?;
        let (suma, coincide) = ventas::validar_pagos(vec![pago.importe], total);
        if !coincide {
            return Err(Error::Validacion(format!(
                "La suma de los pagos ({suma:.2}) no coincide con el total ({total:.2})."
            )));
        }
        medio_pago = pago.medio.clone();
        datos_pago = pago.datos.clone();
        let (recibido, cambio) = if medio_pago == "efectivo" {
            ventas::efectivo(vec![(pago.recibido, pago.importe)])
        } else {
            (0.0, 0.0)
        };
        monto_recibido = recibido;
        pagos.push(pago);
        let detalle = venta_dominio::serializar_detalle(&renglones)?;
        let pagos_json = venta_dominio::serializar_pagos(&pagos)?;
        return Ok(VentaCalculada {
            total,
            detalle,
            descuento_global: datos.descuento_global,
            recargo: datos.recargo,
            monto_recibido,
            vuelto: cambio,
            estado: "activa".to_string(),
            medio_pago,
            datos_pago,
            usuario: datos.usuario,
            cliente: datos.cliente.trim().to_string(),
            pagos: pagos_json,
            renglones,
        });
    }
    if monto_recibido != 0.0 && monto_recibido < total {
        return Err(Error::Validacion(
            "El monto recibido es menor al total.".to_string(),
        ));
    }
    if monto_recibido == 0.0 {
        monto_recibido = total;
    }
    let vuelto = desde_centavos(centavos(monto_recibido) - centavos(total));
    if !medio_pago.is_empty() {
        let pago = Pago::nuevo(
            medio_pago.clone(),
            total,
            datos_pago.clone(),
            monto_recibido,
        )?;
        pagos.push(pago);
    }
    let detalle = venta_dominio::serializar_detalle(&renglones)?;
    let pagos_json = venta_dominio::serializar_pagos(&pagos)?;
    Ok(VentaCalculada {
        total,
        detalle,
        descuento_global: datos.descuento_global,
        recargo: datos.recargo,
        monto_recibido,
        vuelto,
        estado: "activa".to_string(),
        medio_pago,
        datos_pago,
        usuario: datos.usuario,
        cliente: datos.cliente.trim().to_string(),
        pagos: pagos_json,
        renglones,
    })
}

pub fn cobrar(ruta: &str, datos: DatosCobro) -> Result<ResultadoCobro, Error> {
    let motivo = datos.motivo.clone();
    let fecha_iso = datos.fecha_iso.clone();
    let hora = datos.hora.clone();
    let calculada = calcular_venta(datos)?;
    let salidas: Vec<(String, f64)> = calculada
        .renglones
        .iter()
        .filter(|renglon| !venta_dominio::es_codigo_comodin(&renglon.codigo))
        .map(|renglon| (renglon.codigo.clone(), renglon.cantidad))
        .collect();
    let hubo_salidas = !salidas.is_empty();
    let id_venta = db::escribir(ruta, |tx| {
        if !salidas.is_empty() {
            stock::aplicar_lote_en_transaccion(tx, "Salida", &fecha_iso, &motivo, &salidas, false)?;
        }
        let cambios = tx
            .execute(
                "INSERT INTO ventas(fecha, hora, total, detalle, descuento_global, recargo, \
                 monto_recibido, vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos) \
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rusqlite::params![
                    &fecha_iso,
                    &hora,
                    formatear_dos_decimales(calculada.total),
                    &calculada.detalle,
                    formatear_general(calculada.descuento_global),
                    formatear_general(calculada.recargo),
                    formatear_dos_decimales(calculada.monto_recibido),
                    formatear_dos_decimales(calculada.vuelto),
                    &calculada.estado,
                    &calculada.medio_pago,
                    &calculada.datos_pago,
                    &calculada.usuario,
                    &calculada.cliente,
                    &calculada.pagos,
                ],
            )
            .map_err(|_| {
                Error::Negocio("No se pudo completar el cobro. Revisá la venta.".to_string())
            })?;
        if cambios != 1 {
            return Err(Error::Negocio(
                "No se pudo completar el cobro. Revisá la venta.".to_string(),
            ));
        }
        Ok(tx.last_insert_rowid())
    })?;
    Ok(ResultadoCobro {
        id_venta,
        total: calculada.total,
        detalle: calculada.detalle,
        descuento_global: calculada.descuento_global,
        recargo: calculada.recargo,
        monto_recibido: calculada.monto_recibido,
        vuelto: calculada.vuelto,
        estado: calculada.estado,
        medio_pago: calculada.medio_pago,
        datos_pago: calculada.datos_pago,
        usuario: calculada.usuario,
        cliente: calculada.cliente,
        pagos: calculada.pagos,
        hubo_salidas,
    })
}

const CON_DEVOLUCIONES: &str = "No se puede anular una venta con devoluciones activas.";

fn tiene_devoluciones(tx: &Transaction<'_>, id: i64) -> Result<bool, Error> {
    tx.query_row(
        "SELECT EXISTS(SELECT 1 FROM devoluciones WHERE venta_id = ? AND anulada IS NOT 1)",
        [id],
        |fila| fila.get(0),
    )
    .map_err(db::error_sqlite)
}

fn motivo_bloqueo(
    tx: Option<&Transaction<'_>>,
    id: Option<i64>,
    fecha: &str,
    requiere_cuenta: bool,
    ahora_fecha_iso: &str,
    cerrado: Option<bool>,
) -> Result<&'static str, Error> {
    if requiere_cuenta {
        return Ok(AVISO_CUENTA);
    }
    let cerrado = match (cerrado, tx) {
        (None, Some(tx)) => dia_cerrado(tx, fecha)?,
        _ => cerrado.unwrap_or(false),
    };
    if cerrado {
        return Ok(MENSAJE_DIA_CERRADO);
    }
    if anulacion_fuera_de_plazo(fecha, ahora_fecha_iso) {
        return Ok(MENSAJE_PLAZO);
    }
    if let (Some(tx), Some(id)) = (tx, id)
        && tiene_devoluciones(tx, id)?
    {
        return Ok(CON_DEVOLUCIONES);
    }
    Ok("")
}

fn anular_en_tx(
    tx: &Transaction<'_>,
    identificador: &str,
    fecha_iso: &str,
    motivo: &str,
    ahora_fecha_iso: &str,
) -> Result<(Vec<String>, bool), Error> {
    let Some(venta) = fila_venta(tx, identificador)? else {
        return Err(Error::Validacion(
            "No se encontró la venta indicada.".to_string(),
        ));
    };
    if venta.anulada() {
        return Err(Error::Validacion("La venta ya estaba anulada.".to_string()));
    }
    let bloqueo = motivo_bloqueo(
        Some(tx),
        venta.id,
        &venta.fecha,
        venta.requiere_cuenta,
        ahora_fecha_iso,
        None,
    )?;
    if !bloqueo.is_empty() {
        return Err(Error::Validacion(bloqueo.to_string()));
    }
    let mut texto_anulacion = format!("Anulación {}", venta.identificador());
    if !motivo.trim().is_empty() {
        texto_anulacion.push_str(": ");
        texto_anulacion.push_str(motivo.trim());
    }
    let entradas: Vec<(String, f64)> = venta
        .detalle
        .iter()
        .filter(|renglon| !venta_dominio::es_codigo_comodin(&renglon.codigo))
        .map(|renglon| (renglon.codigo.clone(), renglon.cantidad))
        .collect();
    let (ids, faltantes) = stock::aplicar_lote_en_transaccion(
        tx,
        "Entrada",
        fecha_iso,
        &texto_anulacion,
        &entradas,
        true,
    )?;
    let hubo_entradas = !ids.is_empty();
    let cambios = tx
        .execute(
            "UPDATE ventas SET estado = 'anulada' WHERE id = ? AND estado != 'anulada'",
            rusqlite::params![venta.id.unwrap_or_default()],
        )
        .map_err(|_| {
            Error::Negocio("No se pudo completar la anulación. Revisá la venta.".to_string())
        })?;
    if cambios != 1 {
        return Err(Error::Negocio(
            "No se pudo completar la anulación. Revisá la venta.".to_string(),
        ));
    }
    Ok((faltantes, hubo_entradas))
}

pub fn anular(
    ruta: &str,
    identificador: &str,
    fecha_iso: &str,
    motivo: &str,
    ahora_fecha_iso: &str,
) -> Result<(Vec<String>, bool), Error> {
    db::escribir(ruta, |tx| {
        anular_en_tx(tx, identificador, fecha_iso, motivo, ahora_fecha_iso)
    })
}

fn validar_motivo_anulacion(motivo: &str) -> Result<String, Error> {
    let limpio = motivo.trim();
    if limpio.is_empty() {
        return Err(Error::Validacion(
            "Escribí el motivo de la anulación.".to_string(),
        ));
    }
    Ok(limpio.to_string())
}

pub fn anular_con_codigo(
    ruta: &str,
    identificador: &str,
    fecha_iso: &str,
    codigo: &str,
    motivo: &str,
    ahora_fecha_iso: &str,
) -> Result<(String, Vec<String>, bool), Error> {
    db::escribir(ruta, |tx| {
        let Some(etiqueta) = codigo_db::validar_en_tx(tx, codigo)? else {
            return Err(Error::Validacion(MENSAJE_CODIGO_INVALIDO.to_string()));
        };
        let motivo = validar_motivo_anulacion(motivo)?;
        let (faltantes, hubo_entradas) =
            anular_en_tx(tx, identificador, fecha_iso, &motivo, ahora_fecha_iso)?;
        Ok((etiqueta, faltantes, hubo_entradas))
    })
}

fn campo<'py>(datos: &Bound<'py, PyDict>, clave: &str) -> PyResult<Bound<'py, PyAny>> {
    datos
        .get_item(clave)?
        .ok_or_else(|| PyKeyError::new_err(clave.to_string()))
}

#[pyfunction]
pub fn venta_cobrar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<Py<PyDict>> {
    let datos = DatosCobro {
        fecha_iso: campo(datos, "fecha_iso")?.extract()?,
        hora: campo(datos, "hora")?.extract()?,
        lineas: campo(datos, "lineas")?.extract()?,
        descuento_global: campo(datos, "descuento_global")?.extract()?,
        recargo: campo(datos, "recargo")?.extract()?,
        usuario: campo(datos, "usuario")?.extract()?,
        cliente: campo(datos, "cliente")?.extract()?,
        medio_pago: campo(datos, "medio_pago")?.extract()?,
        datos_pago: campo(datos, "datos_pago")?.extract()?,
        monto_recibido: campo(datos, "monto_recibido")?.extract()?,
        pagos: campo(datos, "pagos")?.extract()?,
        motivo: campo(datos, "motivo")?.extract()?,
    };
    let resultado = cobrar(ruta, datos).map_err(|error| error.a_pyerr(py))?;
    let salida = PyDict::new(py);
    salida.set_item("id_venta", resultado.id_venta)?;
    salida.set_item("total", resultado.total)?;
    salida.set_item("detalle", resultado.detalle)?;
    salida.set_item("descuento_global", resultado.descuento_global)?;
    salida.set_item("recargo", resultado.recargo)?;
    salida.set_item("monto_recibido", resultado.monto_recibido)?;
    salida.set_item("vuelto", resultado.vuelto)?;
    salida.set_item("estado", resultado.estado)?;
    salida.set_item("medio_pago", resultado.medio_pago)?;
    salida.set_item("datos_pago", resultado.datos_pago)?;
    salida.set_item("usuario", resultado.usuario)?;
    salida.set_item("cliente", resultado.cliente)?;
    salida.set_item("pagos", resultado.pagos)?;
    salida.set_item("hubo_salidas", resultado.hubo_salidas)?;
    Ok(salida.unbind())
}

#[pyfunction]
pub fn venta_anular(
    py: Python<'_>,
    ruta: &str,
    identificador: &str,
    fecha_iso: &str,
    motivo: &str,
    ahora_fecha_iso: &str,
) -> PyResult<(Vec<String>, bool)> {
    py.detach(|| anular(ruta, identificador, fecha_iso, motivo, ahora_fecha_iso))
        .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn venta_anular_con_codigo(
    py: Python<'_>,
    ruta: &str,
    identificador: &str,
    fecha_iso: &str,
    codigo: &str,
    motivo: &str,
    ahora_fecha_iso: &str,
) -> PyResult<(String, Vec<String>, bool)> {
    py.detach(|| {
        anular_con_codigo(
            ruta,
            identificador,
            fecha_iso,
            codigo,
            motivo,
            ahora_fecha_iso,
        )
    })
    .map_err(|error| error.a_pyerr(py))
}

const COLUMNAS_VENTA_REPO: [&str; 14] = [
    "fecha",
    "hora",
    "total",
    "detalle",
    "descuento_global",
    "recargo",
    "monto_recibido",
    "vuelto",
    "estado",
    "medio_pago",
    "datos_pago",
    "usuario",
    "cliente",
    "pagos",
];

fn paquete_ventas<'py>(
    py: Python<'py>,
    ventas: &[Venta],
    errores: &[estadisticas_db::ErrorLectura],
) -> PyResult<Py<PyDict>> {
    let salida = PyDict::new(py);
    let lista = PyList::empty(py);
    for venta in ventas {
        lista.append(estadisticas_db::agregar_dict_fila(py, venta)?)?;
    }
    salida.set_item("ventas", lista)?;
    salida.set_item("errores", estadisticas_db::errores_dict_py(py, errores)?)?;
    Ok(salida.unbind())
}

#[pyfunction]
#[pyo3(signature = (ruta, desde_iso=None, hasta_iso=None, dia_iso=None))]
pub fn venta_repo_listar(
    py: Python<'_>,
    ruta: &str,
    desde_iso: Option<&str>,
    hasta_iso: Option<&str>,
    dia_iso: Option<&str>,
) -> PyResult<Py<PyDict>> {
    let (ventas, errores) = db::leer(ruta, |tx| {
        if let Some(dia) = dia_iso {
            let sql = format!(
                "SELECT {} FROM ventas WHERE fecha = ? ORDER BY hora DESC",
                ventas_db_columnas()
            );
            estadisticas_db::leer_ventas_sql(tx, &sql, &[&dia])
        } else if let (Some(desde), Some(hasta)) = (desde_iso, hasta_iso) {
            let sql = format!(
                "SELECT {} FROM ventas WHERE fecha BETWEEN ? AND ? ORDER BY id",
                ventas_db_columnas()
            );
            estadisticas_db::leer_ventas_sql(tx, &sql, &[&desde, &hasta])
        } else {
            let sql = format!("SELECT {} FROM ventas ORDER BY id", ventas_db_columnas());
            estadisticas_db::leer_ventas_sql(tx, &sql, &[])
        }
    })
    .map_err(|error| error.a_pyerr(py))?;
    paquete_ventas(py, &ventas, &errores)
}

fn ventas_db_columnas() -> &'static str {
    "id, fecha, hora, total, detalle, descuento_global, recargo, monto_recibido, \
     vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos"
}

fn valores_venta_repo(datos: &Bound<'_, PyDict>) -> PyResult<[String; 14]> {
    let mut salida: [String; 14] = std::array::from_fn(|_| String::new());
    for (indice, columna) in COLUMNAS_VENTA_REPO.iter().enumerate() {
        salida[indice] = py_campo(datos, columna)?.extract()?;
    }
    Ok(salida)
}

fn insertar_venta_repo(tx: &Transaction<'_>, valores: &[String; 14]) -> Result<i64, Error> {
    let cambios = tx
        .execute(
            "INSERT INTO ventas(fecha, hora, total, detalle, descuento_global, recargo, \
             monto_recibido, vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos) \
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rusqlite::params![
                valores[0],
                valores[1],
                valores[2],
                valores[3],
                valores[4],
                valores[5],
                valores[6],
                valores[7],
                valores[8],
                valores[9],
                valores[10],
                valores[11],
                valores[12],
                valores[13],
            ],
        )
        .map_err(db::error_sqlite)?;
    if cambios != 1 {
        return Err(Error::Integridad("No se registró la venta.".to_string()));
    }
    Ok(tx.last_insert_rowid())
}

#[pyfunction]
pub fn venta_repo_agregar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<i64> {
    let valores = valores_venta_repo(datos)?;
    db::escribir(ruta, |tx| insertar_venta_repo(tx, &valores)).map_err(|error| error.a_pyerr(py))
}

fn venta_fila_identificador(
    tx: &Transaction<'_>,
    identificador: &str,
) -> Result<Option<Vec<rusqlite::types::Value>>, Error> {
    let texto = identificador.trim();
    if !texto.is_empty() && texto.chars().all(|c| c.is_ascii_digit()) {
        let id = texto.parse::<i64>().ok();
        let Some(id) = id else {
            return Ok(None);
        };
        let sql = "SELECT id, fecha, hora, total, detalle, descuento_global, recargo, \
             monto_recibido, vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos \
             FROM ventas WHERE id = ?";
        return tx
            .query_row(sql, [id], |fila| {
                let mut valores = Vec::with_capacity(15);
                for indice in 0..15 {
                    valores.push(fila.get::<_, rusqlite::types::Value>(indice)?);
                }
                Ok(valores)
            })
            .optional()
            .map_err(db::error_sqlite);
    }
    let Some((fecha_texto, hora)) = texto.split_once(' ') else {
        return Ok(None);
    };
    let sql = "SELECT id, fecha, hora, total, detalle, descuento_global, recargo, \
         monto_recibido, vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos \
         FROM ventas WHERE fecha = ? AND hora = ? ORDER BY id LIMIT 1";
    tx.query_row(sql, [fecha_texto, hora], |fila| {
        let mut valores = Vec::with_capacity(15);
        for indice in 0..15 {
            valores.push(fila.get::<_, rusqlite::types::Value>(indice)?);
        }
        Ok(valores)
    })
    .optional()
    .map_err(db::error_sqlite)
}

fn campos_venta_repo(valores: &[rusqlite::types::Value]) -> Result<CamposVenta, Error> {
    let id = match &valores[0] {
        rusqlite::types::Value::Integer(valor) => *valor,
        rusqlite::types::Value::Real(valor) => *valor as i64,
        rusqlite::types::Value::Text(texto) => texto.parse::<i64>().unwrap_or(0),
        _ => 0,
    };
    let campo = |indice: usize| -> Result<Option<String>, Error> {
        match &valores[indice] {
            rusqlite::types::Value::Null => Ok(None),
            rusqlite::types::Value::Text(texto) => Ok(Some(texto.clone())),
            rusqlite::types::Value::Blob(bytes) => std::str::from_utf8(bytes)
                .map(|texto| Some(texto.to_string()))
                .map_err(|error| Error::Negocio(format!("utf-8: {error}"))),
            rusqlite::types::Value::Integer(valor) => Ok(Some(valor.to_string())),
            rusqlite::types::Value::Real(_) => Ok(Some(python_str_valor(&valores[indice]))),
        }
    };
    Ok(CamposVenta {
        id: Some(id),
        fecha: campo(1)?.unwrap_or_default(),
        hora: campo(2)?,
        total: campo(3)?,
        detalle: campo(4)?,
        descuento_global: campo(5)?,
        recargo: campo(6)?,
        monto_recibido: campo(7)?,
        vuelto: campo(8)?,
        estado: campo(9)?,
        medio_pago: campo(10)?,
        datos_pago: campo(11)?,
        usuario: campo(12)?,
        cliente: campo(13)?,
        pagos: campo(14)?,
    })
}

#[pyfunction]
pub fn venta_repo_buscar(py: Python<'_>, ruta: &str, identificador: &str) -> PyResult<Py<PyDict>> {
    let (venta, errores) = db::leer(ruta, |tx| {
        let Some(valores) = venta_fila_identificador(tx, identificador)? else {
            return Ok((None, Vec::new()));
        };
        let campos = match campos_venta_repo(&valores) {
            Ok(campos) => campos,
            Err(error) => {
                return Err(error);
            }
        };
        match Venta::desde_campos(campos) {
            Ok(venta) => Ok((Some(venta), Vec::new())),
            Err(motivo) => {
                let id = python_str_valor(&valores[0]);
                let fecha_iso = python_str_valor(&valores[1]);
                let fecha_legible = fecha::formatear_dmy_iso(&fecha_iso).unwrap_or_default();
                let error = estadisticas_db::ErrorLectura {
                    id,
                    fecha: fecha_legible,
                    hora: python_str_valor(&valores[2]),
                    total: python_str_valor(&valores[3]),
                    detalle: python_str_valor(&valores[4]),
                    motivo,
                };
                Ok((None, vec![error]))
            }
        }
    })
    .map_err(|error| error.a_pyerr(py))?;
    let salida = PyDict::new(py);
    match venta {
        Some(venta) => salida.set_item("venta", estadisticas_db::agregar_dict_fila(py, &venta)?)?,
        None => salida.set_item("venta", py.None())?,
    }
    salida.set_item("errores", estadisticas_db::errores_dict_py(py, &errores)?)?;
    Ok(salida.unbind())
}

fn requiere_cuenta_datos(medio_pago: &str, pagos_texto: &str) -> Result<bool, Error> {
    let pagos = venta_dominio::leer_pagos(pagos_texto).map_err(Error::Valor)?;
    Ok(venta_dominio::requiere_cuenta(medio_pago, &pagos))
}

#[pyfunction]
pub fn venta_repo_actualizar(
    py: Python<'_>,
    ruta: &str,
    datos: &Bound<'_, PyDict>,
    referencia: &str,
) -> PyResult<()> {
    let valores = valores_venta_repo(datos)?;
    let nuevo_medio = valores[9].clone();
    let nuevos_pagos = valores[13].clone();
    db::escribir(ruta, |tx| {
        if requiere_cuenta_datos(&nuevo_medio, &nuevos_pagos)? {
            return Err(Error::Valor(AVISO_CUENTA.to_string()));
        }
        let existente = venta_fila_identificador(tx, referencia)?;
        let Some(valores_existentes) = existente else {
            insertar_venta_repo(tx, &valores)?;
            return Ok(());
        };
        let campos = campos_venta_repo(&valores_existentes)?;
        let venta = Venta::desde_campos(campos).map_err(Error::Valor)?;
        if venta.requiere_cuenta {
            return Err(Error::Valor(AVISO_CUENTA.to_string()));
        }
        let id = venta.id.unwrap_or_default();
        if valores[8].trim().eq_ignore_ascii_case("anulada") && tiene_devoluciones(tx, id)? {
            return Err(Error::Valor(CON_DEVOLUCIONES.to_string()));
        }
        tx.execute(
            "UPDATE ventas SET fecha=?, hora=?, total=?, detalle=?, descuento_global=?, \
             recargo=?, monto_recibido=?, vuelto=?, estado=?, medio_pago=?, datos_pago=?, \
             usuario=?, cliente=?, pagos=? WHERE id=?",
            rusqlite::params![
                valores[0],
                valores[1],
                valores[2],
                valores[3],
                valores[4],
                valores[5],
                valores[6],
                valores[7],
                valores[8],
                valores[9],
                valores[10],
                valores[11],
                valores[12],
                valores[13],
                id,
            ],
        )
        .map_err(db::error_sqlite)?;
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
#[pyo3(signature = (ruta=None, fecha_iso="", requiere_cuenta=false, ahora_fecha_iso="", dia_cerrado=None, id_venta=None))]
pub fn anulacion_motivo_bloqueo(
    py: Python<'_>,
    ruta: Option<&str>,
    fecha_iso: &str,
    requiere_cuenta: bool,
    ahora_fecha_iso: &str,
    dia_cerrado: Option<bool>,
    id_venta: Option<i64>,
) -> PyResult<&'static str> {
    let consultar = |tx: Option<&Transaction<'_>>| {
        motivo_bloqueo(
            tx,
            id_venta,
            fecha_iso,
            requiere_cuenta,
            ahora_fecha_iso,
            dia_cerrado,
        )
    };
    match ruta {
        Some(ruta) => db::leer(ruta, |tx| consultar(Some(tx))),
        None => consultar(None),
    }
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn anulacion_fuera_de_plazo(fecha_iso: &str, ahora_fecha_iso: &str) -> bool {
    fecha_iso < ahora_fecha_iso
}

#[pyfunction]
pub fn venta_repo_marcar_anulada(py: Python<'_>, ruta: &str, id_venta: i64) -> PyResult<()> {
    db::escribir(ruta, |tx| {
        let existente = venta_fila_identificador(tx, &id_venta.to_string())?;
        let Some(valores) = existente else {
            return Err(Error::Valor(
                "No se encontró la venta indicada.".to_string(),
            ));
        };
        let campos = campos_venta_repo(&valores)?;
        let venta = Venta::desde_campos(campos).map_err(Error::Valor)?;
        if venta.requiere_cuenta {
            return Err(Error::Valor(AVISO_CUENTA.to_string()));
        }
        if tiene_devoluciones(tx, id_venta)? {
            return Err(Error::Valor(CON_DEVOLUCIONES.to_string()));
        }
        let cambios = tx
            .execute(
                "UPDATE ventas SET estado = 'anulada' WHERE id = ? AND estado != 'anulada'",
                [id_venta],
            )
            .map_err(db::error_sqlite)?;
        if cambios != 1 {
            return Err(Error::Integridad("No se pudo anular la venta.".to_string()));
        }
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn venta_interpretar_codigo(
    py: Python<'_>,
    ruta: &str,
    texto: &str,
) -> PyResult<(String, f64)> {
    let candidatos = ventas::candidatos(texto);
    if candidatos.len() == 1 {
        return Ok(candidatos[0].clone());
    }
    let existentes = db::leer(ruta, |tx| {
        let mut salida = Vec::new();
        for (codigo, cantidad) in &candidatos {
            let existe: Option<i64> = tx
                .query_row(
                    "SELECT 1 FROM productos WHERE codigo = ? LIMIT 1",
                    [codigo],
                    |fila| fila.get(0),
                )
                .optional()
                .map_err(db::error_sqlite)?;
            if existe.is_some() {
                salida.push((codigo.clone(), *cantidad));
            }
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))?;
    if existentes.is_empty() {
        return Ok(candidatos[0].clone());
    }
    let mut existentes = existentes;
    existentes.sort_by_key(|a| std::cmp::Reverse(a.0.len()));
    Ok(existentes[0].clone())
}

#[pyfunction]
pub fn venta_validar_motivo_anulacion(py: Python<'_>, motivo: &str) -> PyResult<String> {
    validar_motivo_anulacion(motivo).map_err(|error| error.a_pyerr(py))
}
