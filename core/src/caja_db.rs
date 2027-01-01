use crate::codigo_db;
use crate::db;
use crate::decimal;
use crate::dinero::redondear;
use crate::errores::Error;
use crate::fecha;
use crate::py_util::{fila_valores, python_str_valor};
use pyo3::exceptions::PyKeyError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use rusqlite::Transaction;
use rusqlite::types::Value;

fn repr_texto(texto: &str) -> String {
    format!("'{texto}'")
}

fn valor_texto(valor: &Value) -> Result<String, String> {
    match valor {
        Value::Null => Ok(String::new()),
        Value::Text(texto) => Ok(texto.clone()),
        Value::Blob(bytes) => std::str::from_utf8(bytes)
            .map(str::to_string)
            .map_err(|error| format!("utf-8: {error}")),
        Value::Integer(valor) => Ok(valor.to_string()),
        Value::Real(valor) => Ok(valor.to_string()),
    }
}

fn valor_f64(valor: &Value) -> Option<f64> {
    match valor {
        Value::Null => Some(0.0),
        Value::Integer(valor) => Some(*valor as f64),
        Value::Real(valor) => Some(*valor),
        Value::Text(texto) => decimal::parse_f64(texto.trim(), false),
        Value::Blob(bytes) => std::str::from_utf8(bytes)
            .ok()
            .and_then(|texto| decimal::parse_f64(texto.trim(), false)),
    }
}

fn valor_bool(valor: &Value) -> bool {
    match valor {
        Value::Integer(valor) => *valor != 0,
        Value::Real(valor) => *valor != 0.0,
        Value::Text(texto) => matches!(texto.as_str(), "1" | "True" | "true"),
        _ => false,
    }
}

fn dia_cerrado(tx: &Transaction<'_>, fecha_iso: &str) -> Result<bool, Error> {
    use rusqlite::OptionalExtension;
    let existe: Option<i64> = tx
        .query_row(
            "SELECT 1 FROM cierres WHERE fecha = ? LIMIT 1",
            [fecha_iso],
            |fila| fila.get::<_, i64>(0),
        )
        .optional()
        .map_err(db::error_sqlite)?;
    Ok(existe.is_some())
}

struct MovimientoCaja {
    id: i64,
    fecha: String,
    hora: String,
    tipo: String,
    concepto: String,
    categoria: String,
    importe: f64,
    usuario: String,
    anulado: bool,
    anulado_por: String,
    motivo_anulacion: String,
}

fn insertar_movimiento<'py>(
    py: Python<'py>,
    movimiento: &MovimientoCaja,
) -> PyResult<Bound<'py, PyDict>> {
    let diccionario = PyDict::new(py);
    diccionario.set_item("id_movimiento", movimiento.id)?;
    diccionario.set_item("fecha", &movimiento.fecha)?;
    diccionario.set_item("hora", &movimiento.hora)?;
    diccionario.set_item("tipo", &movimiento.tipo)?;
    diccionario.set_item("concepto", &movimiento.concepto)?;
    diccionario.set_item("categoria", &movimiento.categoria)?;
    diccionario.set_item("importe", movimiento.importe)?;
    diccionario.set_item("usuario", &movimiento.usuario)?;
    diccionario.set_item("anulado", movimiento.anulado)?;
    diccionario.set_item("anulado_por", &movimiento.anulado_por)?;
    diccionario.set_item("motivo_anulacion", &movimiento.motivo_anulacion)?;
    Ok(diccionario)
}

fn campo<'py>(datos: &Bound<'py, PyDict>, clave: &str) -> PyResult<Bound<'py, PyAny>> {
    datos
        .get_item(clave)?
        .ok_or_else(|| PyKeyError::new_err(clave.to_string()))
}

#[pyfunction]
pub fn caja_registrar(
    py: Python<'_>,
    ruta: &str,
    datos: &Bound<'_, PyDict>,
) -> PyResult<Py<PyDict>> {
    let fecha_iso: String = campo(datos, "fecha_iso")?.extract()?;
    let hora: String = campo(datos, "hora")?.extract()?;
    let tipo: String = campo(datos, "tipo")?.extract()?;
    let concepto: String = campo(datos, "concepto")?.extract()?;
    let importe: f64 = campo(datos, "importe")?.extract()?;
    let categoria: String = campo(datos, "categoria")?.extract()?;
    let usuario: String = campo(datos, "usuario")?.extract()?;
    let turno_cerrado: bool = campo(datos, "turno_cerrado")?.extract()?;
    let resultado = db::escribir(ruta, |tx| {
        if dia_cerrado(tx, &fecha_iso)? {
            return Err(Error::Validacion(
                "No se pueden registrar movimientos: el día está cerrado.".to_string(),
            ));
        }
        if turno_cerrado {
            return Err(Error::Validacion(
                "No se pueden registrar movimientos: el turno está cerrado.".to_string(),
            ));
        }
        if tipo != "ingreso" && tipo != "egreso" {
            return Err(Error::Validacion(format!(
                "Tipo de movimiento inválido: {}",
                repr_texto(&tipo)
            )));
        }
        let concepto = concepto.trim();
        if concepto.is_empty() {
            return Err(Error::Validacion("El concepto es obligatorio.".to_string()));
        }
        if importe <= 0.0 {
            return Err(Error::Validacion(
                "El importe debe ser mayor a cero.".to_string(),
            ));
        }
        let importe = redondear(importe, 2);
        let hora = hora.trim();
        let categoria = categoria.trim();
        let usuario = usuario.trim();
        let cambios = tx
            .execute(
                "INSERT INTO caja_movimientos(fecha, hora, tipo, concepto, categoria, \
                 importe, usuario, anulado, anulado_por, motivo_anulacion) \
                 VALUES (?, ?, ?, ?, ?, ?, ?, 0, '', '')",
                rusqlite::params![fecha_iso, hora, tipo, concepto, categoria, importe, usuario,],
            )
            .map_err(|error| Error::Sqlite(error.to_string()))?;
        if cambios != 1 {
            return Err(Error::Negocio(
                "No se pudo guardar el movimiento de caja.".to_string(),
            ));
        }
        let id = tx.last_insert_rowid();
        Ok(MovimientoCaja {
            id,
            fecha: fecha_iso.clone(),
            hora: hora.to_string(),
            tipo: tipo.clone(),
            concepto: concepto.to_string(),
            categoria: categoria.to_string(),
            importe,
            usuario: usuario.to_string(),
            anulado: false,
            anulado_por: String::new(),
            motivo_anulacion: String::new(),
        })
    })
    .map_err(|error| error.a_pyerr(py))?;
    Ok(insertar_movimiento(py, &resultado)?.unbind())
}

#[pyfunction]
pub fn caja_anular(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<Py<PyDict>> {
    let id_movimiento: i64 = campo(datos, "id_movimiento")?.extract()?;
    let codigo: String = campo(datos, "codigo")?.extract()?;
    let motivo: String = campo(datos, "motivo")?.extract()?;
    let anulado_por: String = campo(datos, "anulado_por")?.extract()?;
    let turno_cerrado: bool = campo(datos, "turno_cerrado")?.extract()?;
    let validar_codigo: bool = campo(datos, "validar_codigo")?.extract()?;
    let revisar_turnos: bool = campo(datos, "revisar_turnos")?.extract()?;
    let resultado = db::escribir(ruta, |tx| {
        let fila = tx
            .query_row(
                "SELECT fecha, hora, tipo, concepto, categoria, importe, usuario, \
                 anulado, anulado_por, motivo_anulacion FROM caja_movimientos WHERE id = ?",
                [id_movimiento],
                |fila| {
                    let mut valores = Vec::with_capacity(10);
                    for indice in 0..10 {
                        valores.push(fila.get::<_, Value>(indice)?);
                    }
                    Ok(valores)
                },
            )
            .ok();
        let Some(valores) = fila else {
            return Err(Error::Validacion(
                "Movimiento de caja no encontrado.".to_string(),
            ));
        };
        let fecha = valor_texto(&valores[0]).map_err(Error::Validacion)?;
        let hora = valor_texto(&valores[1]).map_err(Error::Validacion)?;
        let tipo = valor_texto(&valores[2]).map_err(Error::Validacion)?;
        let concepto = valor_texto(&valores[3]).map_err(Error::Validacion)?;
        let categoria = valor_texto(&valores[4]).map_err(Error::Validacion)?;
        let importe = valor_f64(&valores[5]).unwrap_or(0.0);
        let usuario = valor_texto(&valores[6]).map_err(Error::Validacion)?;
        if valor_bool(&valores[7]) {
            return Err(Error::Validacion(
                "El movimiento ya está anulado.".to_string(),
            ));
        }
        if dia_cerrado(tx, &fecha)? {
            return Err(Error::Validacion(
                "No se puede anular: el día está cerrado.".to_string(),
            ));
        }
        if turno_cerrado {
            return Err(Error::Validacion(
                "No se puede anular: el turno está cerrado.".to_string(),
            ));
        }
        if revisar_turnos {
            let mut sentencia = tx
                .prepare(
                    "SELECT fecha_apertura, hora_apertura, fecha_cierre, hora_cierre \
                     FROM turnos WHERE estado = 'cerrado' AND fecha_cierre IS NOT NULL \
                     ORDER BY id",
                )
                .map_err(db::error_sqlite)?;
            let filas = sentencia
                .query_map([], |fila| {
                    Ok((
                        fila.get::<_, Option<String>>(0)?,
                        fila.get::<_, Option<String>>(1)?,
                        fila.get::<_, Option<String>>(2)?,
                        fila.get::<_, Option<String>>(3)?,
                    ))
                })
                .map_err(db::error_sqlite)?;
            let punto = (fecha.as_str(), hora.as_str());
            for fila in filas {
                let (inicio_fecha, inicio_hora, fin_fecha, fin_hora) =
                    fila.map_err(db::error_sqlite)?;
                if let (Some(inicio_fecha), Some(fin_fecha)) = (inicio_fecha, fin_fecha) {
                    let inicio = (inicio_fecha.as_str(), inicio_hora.as_deref().unwrap_or(""));
                    let fin = (fin_fecha.as_str(), fin_hora.as_deref().unwrap_or(""));
                    if inicio <= punto && punto < fin {
                        return Err(Error::Validacion(
                            "No se puede anular: el turno está cerrado.".to_string(),
                        ));
                    }
                }
            }
        }
        let motivo = motivo.trim();
        if motivo.is_empty() {
            return Err(Error::Validacion(
                "Escribí el motivo de la anulación.".to_string(),
            ));
        }
        let mut supervisor = anulado_por.trim().to_string();
        if validar_codigo {
            let Some(etiqueta) = codigo_db::validar_en_tx(tx, &codigo)? else {
                return Err(Error::Validacion("El código no es válido.".to_string()));
            };
            if !etiqueta.is_empty() {
                supervisor = etiqueta.trim().to_string();
            }
        } else if codigo.trim().is_empty() {
            return Err(Error::Validacion("El código no es válido.".to_string()));
        }
        if supervisor.is_empty() {
            supervisor = "supervisor".to_string();
        }
        let cambios = tx
            .execute(
                "UPDATE caja_movimientos SET anulado = 1, anulado_por = ?, \
                 motivo_anulacion = ? WHERE id = ?",
                rusqlite::params![supervisor, motivo, id_movimiento],
            )
            .map_err(|error| Error::Sqlite(error.to_string()))?;
        if cambios != 1 {
            return Err(Error::Negocio(
                "No se pudo anular el movimiento de caja.".to_string(),
            ));
        }
        Ok(MovimientoCaja {
            id: id_movimiento,
            fecha,
            hora,
            tipo,
            concepto,
            categoria,
            importe,
            usuario,
            anulado: true,
            anulado_por: supervisor,
            motivo_anulacion: motivo.to_string(),
        })
    })
    .map_err(|error| error.a_pyerr(py))?;
    Ok(insertar_movimiento(py, &resultado)?.unbind())
}

fn dict_caja<'py>(py: Python<'py>, valores: &[Value]) -> Option<PyResult<Bound<'py, PyDict>>> {
    let fecha_texto = python_str_valor(&valores[1]);
    let fecha_legible = fecha::formatear_dmy_iso(&fecha_texto)?;
    let diccionario = PyDict::new(py);
    let columnas = [
        "id",
        "fecha",
        "hora",
        "tipo",
        "concepto",
        "categoria",
        "importe",
        "usuario",
        "anulado",
        "anulado_por",
        "motivo_anulacion",
    ];
    let resultado = (|| -> PyResult<()> {
        for (indice, columna) in columnas.iter().enumerate() {
            if *columna == "fecha" {
                diccionario.set_item(*columna, &fecha_legible)?;
            } else {
                diccionario.set_item(*columna, python_str_valor(&valores[indice]))?;
            }
        }
        Ok(())
    })();
    Some(resultado.map(|()| diccionario))
}

fn consultar_caja(
    tx: &Transaction<'_>,
    desde_iso: Option<&str>,
    hasta_iso: Option<&str>,
) -> Result<Vec<Vec<Value>>, Error> {
    let mut salida = Vec::new();
    match (desde_iso, hasta_iso) {
        (Some(desde), Some(hasta)) => {
            let mut sentencia = tx
                .prepare(
                    "SELECT id, fecha, hora, tipo, concepto, categoria, importe, usuario, \
                     anulado, anulado_por, motivo_anulacion FROM caja_movimientos \
                     WHERE fecha BETWEEN ? AND ? ORDER BY id",
                )
                .map_err(db::error_sqlite)?;
            let filas = sentencia
                .query_map([desde, hasta], |fila| fila_valores(fila, 11))
                .map_err(db::error_sqlite)?;
            for fila in filas {
                salida.push(fila.map_err(db::error_sqlite)?);
            }
        }
        _ => {
            let mut sentencia = tx
                .prepare(
                    "SELECT id, fecha, hora, tipo, concepto, categoria, importe, usuario, \
                     anulado, anulado_por, motivo_anulacion FROM caja_movimientos ORDER BY id",
                )
                .map_err(db::error_sqlite)?;
            let filas = sentencia
                .query_map([], |fila| fila_valores(fila, 11))
                .map_err(db::error_sqlite)?;
            for fila in filas {
                salida.push(fila.map_err(db::error_sqlite)?);
            }
        }
    }
    Ok(salida)
}

#[pyfunction]
#[pyo3(signature = (ruta, desde_iso=None, hasta_iso=None))]
pub fn caja_listar(
    py: Python<'_>,
    ruta: &str,
    desde_iso: Option<&str>,
    hasta_iso: Option<&str>,
) -> PyResult<Py<PyList>> {
    let filas = db::leer(ruta, |tx| consultar_caja(tx, desde_iso, hasta_iso))
        .map_err(|error| error.a_pyerr(py))?;
    let lista = PyList::empty(py);
    for valores in filas {
        if let Some(resultado) = dict_caja(py, &valores) {
            lista.append(resultado?)?;
        }
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn caja_obtener(
    py: Python<'_>,
    ruta: &str,
    id_movimiento: i64,
) -> PyResult<Option<Py<PyDict>>> {
    let fila = db::leer(ruta, |tx| {
        use rusqlite::OptionalExtension;
        tx.query_row(
            "SELECT id, fecha, hora, tipo, concepto, categoria, importe, usuario, \
             anulado, anulado_por, motivo_anulacion FROM caja_movimientos WHERE id = ?",
            [id_movimiento],
            |fila| fila_valores(fila, 11),
        )
        .optional()
        .map_err(db::error_sqlite)
    })
    .map_err(|error| error.a_pyerr(py))?;
    match fila.and_then(|valores| dict_caja(py, &valores)) {
        Some(resultado) => Ok(Some(resultado?.unbind())),
        None => Ok(None),
    }
}

#[pyfunction]
pub fn caja_repo_agregar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<i64> {
    let fecha_iso: String = campo(datos, "fecha_iso")?.extract()?;
    let hora: String = campo(datos, "hora")?.extract()?;
    let tipo: String = campo(datos, "tipo")?.extract()?;
    let concepto: String = campo(datos, "concepto")?.extract()?;
    let categoria: String = campo(datos, "categoria")?.extract()?;
    let importe: f64 = campo(datos, "importe")?.extract()?;
    let usuario: String = campo(datos, "usuario")?.extract()?;
    let anulado: bool = campo(datos, "anulado")?.extract()?;
    let anulado_por: String = campo(datos, "anulado_por")?.extract()?;
    let motivo_anulacion: String = campo(datos, "motivo_anulacion")?.extract()?;
    db::escribir(ruta, |tx| {
        let cambios = tx
            .execute(
                "INSERT INTO caja_movimientos(fecha, hora, tipo, concepto, categoria, \
                 importe, usuario, anulado, anulado_por, motivo_anulacion) \
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rusqlite::params![
                    fecha_iso,
                    hora,
                    tipo,
                    concepto,
                    categoria,
                    importe,
                    usuario,
                    if anulado { 1 } else { 0 },
                    anulado_por,
                    motivo_anulacion,
                ],
            )
            .map_err(db::error_sqlite)?;
        if cambios != 1 {
            return Err(Error::Negocio(
                "No se pudo guardar el movimiento de caja.".to_string(),
            ));
        }
        Ok(tx.last_insert_rowid())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn caja_repo_actualizar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<()> {
    let id_movimiento: i64 = campo(datos, "id_movimiento")?.extract()?;
    let fecha_iso: String = campo(datos, "fecha_iso")?.extract()?;
    let hora: String = campo(datos, "hora")?.extract()?;
    let tipo: String = campo(datos, "tipo")?.extract()?;
    let concepto: String = campo(datos, "concepto")?.extract()?;
    let categoria: String = campo(datos, "categoria")?.extract()?;
    let importe: f64 = campo(datos, "importe")?.extract()?;
    let usuario: String = campo(datos, "usuario")?.extract()?;
    let anulado: bool = campo(datos, "anulado")?.extract()?;
    let anulado_por: String = campo(datos, "anulado_por")?.extract()?;
    let motivo_anulacion: String = campo(datos, "motivo_anulacion")?.extract()?;
    db::escribir(ruta, |tx| {
        tx.execute(
            "UPDATE caja_movimientos SET fecha = ?, hora = ?, tipo = ?, concepto = ?, \
             categoria = ?, importe = ?, usuario = ?, anulado = ?, anulado_por = ?, \
             motivo_anulacion = ? WHERE id = ?",
            rusqlite::params![
                fecha_iso,
                hora,
                tipo,
                concepto,
                categoria,
                importe,
                usuario,
                if anulado { 1 } else { 0 },
                anulado_por,
                motivo_anulacion,
                id_movimiento,
            ],
        )
        .map_err(db::error_sqlite)?;
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn caja_listar_intervalo(
    py: Python<'_>,
    ruta: &str,
    inicio_fecha: &str,
    inicio_hora: &str,
    fin_fecha: &str,
    fin_hora: &str,
    incluir_fin: bool,
) -> PyResult<Py<PyList>> {
    let filas = db::leer(ruta, |tx| {
        consultar_caja(tx, Some(inicio_fecha), Some(fin_fecha))
    })
    .map_err(|error| error.a_pyerr(py))?;
    let lista = PyList::empty(py);
    for valores in filas {
        let fecha = python_str_valor(&valores[1]);
        let hora = python_str_valor(&valores[2]);
        if hora.is_empty() {
            continue;
        }
        let punto = (fecha.as_str(), hora.as_str());
        let inicio = (inicio_fecha, inicio_hora);
        let fin = (fin_fecha, fin_hora);
        let dentro = punto >= inicio
            && if incluir_fin {
                punto <= fin
            } else {
                punto < fin
            };
        if !dentro {
            continue;
        }
        if let Some(resultado) = dict_caja(py, &valores) {
            lista.append(resultado?)?;
        }
    }
    Ok(lista.unbind())
}
