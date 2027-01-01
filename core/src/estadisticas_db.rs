use crate::db;
use crate::errores::Error;
use crate::estadisticas::{self, Devolucion, Renglon};
use crate::fecha;
use crate::venta_dominio::{CamposVenta, Venta};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use rusqlite::types::Value;
use rusqlite::{Row, Transaction};

const COLUMNAS: &str = "id, fecha, hora, total, detalle, descuento_global, recargo, \
    monto_recibido, vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos";

type GrupoDevolucion = (f64, Vec<(String, f64, f64)>);
type DevolucionesLeidas = (Vec<Devolucion>, Vec<(i32, f64)>);

fn valor_texto(valor: &Value) -> Result<Option<String>, String> {
    match valor {
        Value::Null => Ok(None),
        Value::Text(texto) => Ok(Some(texto.clone())),
        Value::Blob(bytes) => std::str::from_utf8(bytes)
            .map(|texto| Some(texto.to_string()))
            .map_err(|error| format!("'utf-8' codec can't decode bytes: {error}")),
        Value::Integer(valor) => Ok(Some(valor.to_string())),
        Value::Real(valor) => Ok(Some(python_str_float(*valor))),
    }
}

fn valor_texto_error(valor: &Value) -> String {
    match valor {
        Value::Null => String::new(),
        Value::Text(texto) => texto.clone(),
        Value::Blob(bytes) => String::from_utf8_lossy(bytes).to_string(),
        Value::Integer(valor) => valor.to_string(),
        Value::Real(valor) => python_str_float(*valor),
    }
}

fn python_str_float(valor: f64) -> String {
    if valor.fract() == 0.0 && valor.abs() < 1e15 {
        format!("{valor:.1}")
    } else {
        format!("{valor}")
    }
}

fn valor_f64(valor: &Value) -> Option<f64> {
    match valor {
        Value::Null => Some(0.0),
        Value::Integer(valor) => Some(*valor as f64),
        Value::Real(valor) => Some(*valor),
        Value::Text(texto) => crate::decimal::parse_f64(texto.trim(), false),
        Value::Blob(bytes) => std::str::from_utf8(bytes)
            .ok()
            .and_then(|texto| crate::decimal::parse_f64(texto.trim(), false)),
    }
}

fn fila_valores(fila: &Row<'_>, cantidad: usize) -> rusqlite::Result<Vec<Value>> {
    let mut valores = Vec::with_capacity(cantidad);
    for indice in 0..cantidad {
        valores.push(fila.get::<_, Value>(indice)?);
    }
    Ok(valores)
}

fn campos_desde_valores(id: i64, valores: &[Value]) -> Result<CamposVenta, String> {
    let campo = |indice: usize| valor_texto(&valores[indice]);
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

pub(crate) struct ErrorLectura {
    pub id: String,
    pub fecha: String,
    pub hora: String,
    pub total: String,
    pub detalle: String,
    pub motivo: String,
}

fn error_lectura(id: &Value, valores: &[Value], motivo: String) -> ErrorLectura {
    let id_texto = valor_texto_error(id);
    let fecha_texto = valor_texto(&valores[1])
        .ok()
        .flatten()
        .and_then(|texto| fecha::formatear_dmy_iso(&texto))
        .unwrap_or_default();
    ErrorLectura {
        id: id_texto,
        fecha: fecha_texto,
        hora: valor_texto_error(&valores[2]),
        total: valor_texto_error(&valores[3]),
        detalle: valor_texto_error(&valores[4]),
        motivo,
    }
}

pub(crate) fn leer_ventas_sql(
    tx: &Transaction<'_>,
    sql: &str,
    parametros: &[&dyn rusqlite::ToSql],
) -> Result<(Vec<Venta>, Vec<ErrorLectura>), Error> {
    let mut sentencia = tx.prepare(sql).map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map(parametros, |fila| fila_valores(fila, 15))
        .map_err(db::error_sqlite)?;
    let mut ventas = Vec::new();
    let mut errores = Vec::new();
    for fila in filas {
        let valores = fila.map_err(db::error_sqlite)?;
        let id_valor = &valores[0];
        let id = match id_valor {
            Value::Integer(valor) => *valor,
            Value::Real(valor) => *valor as i64,
            Value::Text(texto) => texto.parse::<i64>().unwrap_or(0),
            _ => 0,
        };
        match campos_desde_valores(id, &valores).and_then(Venta::desde_campos) {
            Ok(venta) => ventas.push(venta),
            Err(motivo) => errores.push(error_lectura(id_valor, &valores, motivo)),
        }
    }
    Ok((ventas, errores))
}

fn leer_ventas(
    tx: &Transaction<'_>,
    desde_iso: &str,
    hasta_iso: &str,
) -> Result<(Vec<Venta>, Vec<ErrorLectura>), Error> {
    let sql = format!("SELECT {COLUMNAS} FROM ventas WHERE fecha BETWEEN ? AND ? ORDER BY id");
    leer_ventas_sql(tx, &sql, &[&desde_iso, &hasta_iso])
}

fn leer_devoluciones(
    tx: &Transaction<'_>,
    desde_iso: &str,
    hasta_iso: &str,
) -> Result<DevolucionesLeidas, Error> {
    let mut devueltas: Vec<Devolucion> = Vec::new();
    let mut sentencia = tx
        .prepare(
            "SELECT d.id, d.total, i.codigo_producto, i.cantidad, i.subtotal \
             FROM devoluciones d LEFT JOIN devolucion_items i ON i.devolucion_id = d.id \
             WHERE d.anulada = 0 AND d.fecha BETWEEN ? AND ? ORDER BY d.fecha, d.id, i.id",
        )
        .map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map([desde_iso, hasta_iso], |fila| fila_valores(fila, 5))
        .map_err(db::error_sqlite)?;
    let mut clave_actual: Option<(i64, f64)> = None;
    let mut items_actuales: Vec<(String, f64, f64)> = Vec::new();
    let mut actual: Option<GrupoDevolucion> = None;
    for fila in filas {
        let valores = fila.map_err(db::error_sqlite)?;
        let id = match &valores[0] {
            Value::Integer(valor) => *valor,
            Value::Real(valor) => *valor as i64,
            _ => 0,
        };
        let total = valor_f64(&valores[1]).unwrap_or(0.0);
        let clave = (id, total);
        if clave_actual != Some(clave) {
            if let Some((importe, items)) = actual.take() {
                devueltas.push((importe, items));
            }
            clave_actual = Some(clave);
            items_actuales = Vec::new();
            actual = Some((total, Vec::new()));
        }
        if !matches!(&valores[2], Value::Null) {
            let codigo = valor_texto(&valores[2])
                .unwrap_or_default()
                .unwrap_or_default();
            let cantidad = valor_f64(&valores[3]).unwrap_or(0.0);
            let subtotal = valor_f64(&valores[4]).unwrap_or(0.0);
            items_actuales.push((codigo, cantidad, subtotal));
            if let Some((_, items)) = actual.as_mut() {
                *items = items_actuales.clone();
            }
        }
    }
    if let Some((importe, items)) = actual.take() {
        devueltas.push((importe, items));
    }
    let mut por_dia = Vec::new();
    let mut sentencia = tx
        .prepare(
            "SELECT fecha, SUM(total) FROM devoluciones \
             WHERE anulada = 0 AND fecha BETWEEN ? AND ? GROUP BY fecha",
        )
        .map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map([desde_iso, hasta_iso], |fila| fila_valores(fila, 2))
        .map_err(db::error_sqlite)?;
    for fila in filas {
        let valores = fila.map_err(db::error_sqlite)?;
        let fecha_texto = match valor_texto(&valores[0]) {
            Ok(Some(texto)) => texto,
            _ => continue,
        };
        let Some(ordinal) = fecha::ordinal_iso(&fecha_texto) else {
            continue;
        };
        let total = valor_f64(&valores[1]).unwrap_or(0.0);
        por_dia.push((ordinal, total));
    }
    Ok((devueltas, por_dia))
}

fn datos_informe(
    ruta: &str,
    desde_iso: &str,
    hasta_iso: &str,
) -> Result<(Vec<Venta>, Vec<ErrorLectura>, estadisticas::InformePublico), Error> {
    let (ventas, errores, devueltas, por_dia) = db::leer(ruta, |tx| {
        let (ventas, errores) = leer_ventas(tx, desde_iso, hasta_iso)?;
        let (devueltas, por_dia) = leer_devoluciones(tx, desde_iso, hasta_iso)?;
        Ok((ventas, errores, devueltas, por_dia))
    })?;
    let mut lineas_ventas = Vec::new();
    for venta in &ventas {
        if venta.anulada() {
            continue;
        }
        let Some(ordinal) = fecha::ordinal_iso(&venta.fecha) else {
            return Err(Error::Validacion(format!(
                "Fecha de venta inválida: {}",
                venta.fecha
            )));
        };
        let detalle: Vec<Renglon> = venta
            .detalle
            .iter()
            .map(|renglon| {
                (
                    renglon.codigo.clone(),
                    renglon.nombre.clone(),
                    renglon.cantidad,
                    renglon.precio_unitario,
                    renglon.descuento,
                )
            })
            .collect();
        lineas_ventas.push((ordinal, venta.total, detalle));
    }
    let (resumen, ranking, dias) = estadisticas::calcular(lineas_ventas, devueltas, por_dia);
    Ok((
        ventas,
        errores,
        estadisticas::InformePublico {
            resumen,
            ranking,
            dias,
        },
    ))
}

pub(crate) fn agregar_dict_fila<'py>(
    py: Python<'py>,
    venta: &Venta,
) -> PyResult<Bound<'py, PyDict>> {
    let diccionario = PyDict::new(py);
    diccionario.set_item("id", venta.id.unwrap_or_default())?;
    diccionario.set_item("fecha", &venta.fecha)?;
    diccionario.set_item("hora", &venta.hora)?;
    diccionario.set_item("total", venta.total)?;
    diccionario.set_item("descuento_global", venta.descuento_global)?;
    diccionario.set_item("recargo", venta.recargo)?;
    diccionario.set_item("monto_recibido", venta.monto_recibido)?;
    diccionario.set_item("vuelto", venta.vuelto)?;
    diccionario.set_item("estado", &venta.estado)?;
    diccionario.set_item("medio_pago", &venta.medio_pago)?;
    diccionario.set_item("datos_pago", &venta.datos_pago)?;
    diccionario.set_item("usuario", &venta.usuario)?;
    diccionario.set_item("cliente", &venta.cliente)?;
    diccionario.set_item("pagos_explicitos", venta.pagos_explicitos)?;
    let detalle = PyList::empty(py);
    for renglon in &venta.detalle {
        detalle.append((
            &renglon.codigo,
            &renglon.nombre,
            renglon.cantidad,
            renglon.precio_unitario,
            renglon.alicuota_iva,
            renglon.descuento,
        ))?;
    }
    diccionario.set_item("detalle", detalle)?;
    let pagos = PyList::empty(py);
    for pago in &venta.pagos {
        pagos.append((&pago.medio, pago.importe, &pago.datos, pago.recibido))?;
    }
    diccionario.set_item("pagos", pagos)?;
    Ok(diccionario)
}

pub(crate) fn errores_dict_py(py: Python<'_>, errores: &[ErrorLectura]) -> PyResult<Py<PyList>> {
    let lista = PyList::empty(py);
    for error in errores {
        let diccionario = PyDict::new(py);
        diccionario.set_item("id", &error.id)?;
        diccionario.set_item("fecha", &error.fecha)?;
        diccionario.set_item("hora", &error.hora)?;
        diccionario.set_item("total", &error.total)?;
        diccionario.set_item("detalle", &error.detalle)?;
        diccionario.set_item("motivo", &error.motivo)?;
        lista.append(diccionario)?;
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn estadisticas_informe(
    py: Python<'_>,
    ruta: &str,
    desde_iso: &str,
    hasta_iso: &str,
) -> PyResult<Py<PyDict>> {
    let (ventas, errores, informe) =
        datos_informe(ruta, desde_iso, hasta_iso).map_err(|error| error.a_pyerr(py))?;
    let salida = PyDict::new(py);
    let resumen = PyList::empty(py);
    resumen.append(informe.resumen.0 as i64)?;
    resumen.append(informe.resumen.1)?;
    resumen.append(informe.resumen.2)?;
    resumen.append(informe.resumen.3)?;
    resumen.append(informe.resumen.4)?;
    salida.set_item("resumen", resumen)?;
    let productos = PyList::empty(py);
    for producto in &informe.ranking {
        productos.append((&producto.0, &producto.1, producto.2, producto.3))?;
    }
    salida.set_item("productos", productos)?;
    let dias = PyDict::new(py);
    for (dia, importe) in &informe.dias {
        dias.set_item(dia, importe)?;
    }
    salida.set_item("dias", dias)?;
    let lista_ventas = PyList::empty(py);
    for venta in &ventas {
        lista_ventas.append(agregar_dict_fila(py, venta)?)?;
    }
    salida.set_item("ventas", lista_ventas)?;
    let lista_errores = PyList::empty(py);
    for error in &errores {
        let diccionario = PyDict::new(py);
        diccionario.set_item("id", &error.id)?;
        diccionario.set_item("fecha", &error.fecha)?;
        diccionario.set_item("hora", &error.hora)?;
        diccionario.set_item("total", &error.total)?;
        diccionario.set_item("detalle", &error.detalle)?;
        diccionario.set_item("motivo", &error.motivo)?;
        lista_errores.append(diccionario)?;
    }
    salida.set_item("errores", lista_errores)?;
    Ok(salida.unbind())
}

#[pyfunction]
pub fn estadisticas_primera_fecha(py: Python<'_>, ruta: &str) -> PyResult<Option<String>> {
    let fecha = db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare("SELECT fecha FROM ventas WHERE COALESCE(estado, '') != 'anulada'")
            .map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map([], |fila| fila.get::<_, String>(0))
            .map_err(db::error_sqlite)?;
        let mut minima: Option<String> = None;
        for fila in filas {
            let fecha = fila.map_err(db::error_sqlite)?;
            if crate::fecha::parse_iso(&fecha).is_none() {
                continue;
            }
            if minima.as_ref().is_none_or(|actual| fecha < *actual) {
                minima = Some(fecha);
            }
        }
        Ok(minima)
    })
    .map_err(|error| error.a_pyerr(py))?;
    Ok(fecha)
}
