use crate::db;
use crate::errores::Error;
use crate::fecha;
use crate::py_util::{campo, fila_valores, python_str_valor};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use rusqlite::types::Value;

fn dict_movimiento<'py>(
    py: Python<'py>,
    valores: &[Value],
) -> Option<PyResult<Bound<'py, PyDict>>> {
    let fecha_texto = python_str_valor(&valores[1]);
    let fecha_legible = fecha::formatear_dmy_iso(&fecha_texto)?;
    let tipo = python_str_valor(&valores[3]);
    if !matches!(tipo.as_str(), "Entrada" | "Salida" | "Ajuste") {
        return None;
    }
    let diccionario = PyDict::new(py);
    let resultado = (|| -> PyResult<()> {
        diccionario.set_item("id_movimiento", python_str_valor(&valores[0]))?;
        diccionario.set_item("fecha", fecha_legible)?;
        diccionario.set_item("codigo_producto", python_str_valor(&valores[2]))?;
        diccionario.set_item("tipo", tipo)?;
        diccionario.set_item("cantidad", python_str_valor(&valores[4]))?;
        diccionario.set_item("motivo", python_str_valor(&valores[5]))?;
        Ok(())
    })();
    Some(resultado.map(|()| diccionario))
}

#[pyfunction]
pub fn movimiento_listar(py: Python<'_>, ruta: &str) -> PyResult<Py<PyList>> {
    let filas = db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare(
                "SELECT id_movimiento, fecha, codigo_producto, tipo, cantidad, motivo \
                 FROM movimientos ORDER BY id_movimiento",
            )
            .map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map([], |fila| fila_valores(fila, 6))
            .map_err(db::error_sqlite)?;
        let mut salida = Vec::new();
        for fila in filas {
            salida.push(fila.map_err(db::error_sqlite)?);
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))?;
    let lista = PyList::empty(py);
    for valores in filas {
        if let Some(resultado) = dict_movimiento(py, &valores) {
            lista.append(resultado?)?;
        }
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn movimiento_agregar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<i64> {
    let fecha_iso: String = campo(datos, "fecha_iso")?.extract()?;
    let codigo: String = campo(datos, "codigo_producto")?.extract()?;
    let tipo: String = campo(datos, "tipo")?.extract()?;
    let cantidad: f64 = campo(datos, "cantidad")?.extract()?;
    let motivo: String = campo(datos, "motivo")?.extract()?;
    db::escribir(ruta, |tx| {
        let cambios = tx
            .execute(
                "INSERT INTO movimientos(fecha, codigo_producto, tipo, cantidad, motivo) \
                 VALUES (?, ?, ?, ?, ?)",
                rusqlite::params![fecha_iso, codigo, tipo, cantidad, motivo],
            )
            .map_err(db::error_sqlite)?;
        if cambios != 1 {
            return Err(Error::Integridad(
                "No se registró el movimiento de stock.".to_string(),
            ));
        }
        Ok(tx.last_insert_rowid())
    })
    .map_err(|error| error.a_pyerr(py))
}

fn consultar_movimientos_filtrados(
    py: Python<'_>,
    ruta: &str,
    desde_iso: Option<&str>,
    hasta_iso: Option<&str>,
    tipo: Option<&str>,
    motivo: &str,
) -> PyResult<Py<PyList>> {
    let mut sql = String::from(
        "SELECT id_movimiento, fecha, codigo_producto, tipo, cantidad, motivo \
         FROM movimientos WHERE 1=1",
    );
    let mut parametros: Vec<String> = Vec::new();
    if let Some(desde) = desde_iso {
        sql.push_str(" AND fecha >= ?");
        parametros.push(desde.to_string());
    }
    if let Some(hasta) = hasta_iso {
        sql.push_str(" AND fecha <= ?");
        parametros.push(hasta.to_string());
    }
    if let Some(tipo) = tipo {
        sql.push_str(" AND tipo = ?");
        parametros.push(tipo.to_string());
    }
    if !motivo.is_empty() {
        if motivo == "Devolución venta" {
            sql.push_str(" AND motivo LIKE 'Devolución venta%'");
        } else {
            sql.push_str(" AND motivo = ?");
            parametros.push(motivo.to_string());
        }
    }
    sql.push_str(" ORDER BY id_movimiento DESC");
    let filas = db::leer(ruta, |tx| {
        let mut sentencia = tx.prepare(&sql).map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map(rusqlite::params_from_iter(parametros.iter()), |fila| {
                fila_valores(fila, 6)
            })
            .map_err(db::error_sqlite)?;
        let mut salida = Vec::new();
        for fila in filas {
            salida.push(fila.map_err(db::error_sqlite)?);
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))?;
    let lista = PyList::empty(py);
    for valores in filas {
        if let Some(resultado) = dict_movimiento(py, &valores) {
            lista.append(resultado?)?;
        }
    }
    Ok(lista.unbind())
}

#[pyfunction]
#[pyo3(signature = (ruta, desde_iso=None, hasta_iso=None, tipo=None, motivo=""))]
pub fn movimiento_filtrar(
    py: Python<'_>,
    ruta: &str,
    desde_iso: Option<&str>,
    hasta_iso: Option<&str>,
    tipo: Option<&str>,
    motivo: &str,
) -> PyResult<Py<PyList>> {
    consultar_movimientos_filtrados(py, ruta, desde_iso, hasta_iso, tipo, motivo)
}

#[pyfunction]
pub fn movimiento_motivos(py: Python<'_>, ruta: &str) -> PyResult<Vec<String>> {
    let motivos = db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare("SELECT DISTINCT motivo FROM movimientos WHERE motivo != ''")
            .map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map([], |fila| fila.get::<_, String>(0))
            .map_err(db::error_sqlite)?;
        let mut salida = std::collections::BTreeSet::new();
        for fila in filas {
            let motivo = fila.map_err(db::error_sqlite)?;
            if !motivo.starts_with("Devolución venta") {
                salida.insert(motivo);
            }
        }
        Ok(salida.into_iter().collect::<Vec<_>>())
    })
    .map_err(|error| error.a_pyerr(py))?;
    Ok(motivos)
}

#[pyfunction]
pub fn movimiento_hay_devoluciones(py: Python<'_>, ruta: &str) -> PyResult<bool> {
    db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare("SELECT 1 FROM movimientos WHERE motivo LIKE 'Devolución venta%' LIMIT 1")
            .map_err(db::error_sqlite)?;
        let existe = sentencia.exists([]).map_err(db::error_sqlite)?;
        Ok(existe)
    })
    .map_err(|error| error.a_pyerr(py))
}
