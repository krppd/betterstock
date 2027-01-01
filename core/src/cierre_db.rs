use crate::arqueo_db;
use crate::db;
use crate::dinero::{centavos, desde_centavos};
use crate::errores::Error;
use crate::fecha;
use crate::py_util::python_str_valor;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use rusqlite::types::Value;
use rusqlite::{OptionalExtension, Row, Transaction};
use std::collections::HashMap;
const ORDEN_MEDIOS: [&str; 5] = [
    "efectivo",
    "debito",
    "credito",
    "mercadopago",
    "transferencia",
];

fn fila_valores(fila: &Row<'_>, cantidad: usize) -> rusqlite::Result<Vec<Value>> {
    let mut valores = Vec::with_capacity(cantidad);
    for indice in 0..cantidad {
        valores.push(fila.get::<_, Value>(indice)?);
    }
    Ok(valores)
}

fn formatear_importe(cents: i128) -> String {
    let negativo = cents < 0;
    let absoluto = cents.abs();
    format!(
        "{}{}.{:02}",
        if negativo { "-" } else { "" },
        absoluto / 100,
        absoluto % 100
    )
}

fn formatear_dos(valor: f64) -> String {
    format!("{valor:.2}")
}

fn medios_texto(medios: &HashMap<String, i128>) -> String {
    let mut partes: Vec<String> = Vec::new();
    for codigo in ORDEN_MEDIOS {
        if let Some(&cents) = medios.get(codigo)
            && cents > 0
        {
            partes.push(format!("{codigo}:{}", formatear_importe(cents)));
        }
    }
    let mut otros: Vec<(&String, &i128)> = medios
        .iter()
        .filter(|(codigo, cents)| !ORDEN_MEDIOS.contains(&codigo.as_str()) && **cents > 0)
        .collect();
    otros.sort_by(|a, b| a.0.cmp(b.0));
    for (codigo, cents) in otros {
        partes.push(format!("{codigo}:{}", formatear_importe(*cents)));
    }
    partes.join(";")
}

#[pyfunction]
pub fn cierre_ya_cerrado(py: Python<'_>, ruta: &str, fecha_iso: &str) -> PyResult<bool> {
    db::leer(ruta, |tx| {
        let existe: Option<i64> = tx
            .query_row(
                "SELECT 1 FROM cierres WHERE fecha = ? LIMIT 1",
                [fecha_iso],
                |fila| fila.get::<_, i64>(0),
            )
            .optional()
            .map_err(db::error_sqlite)?;
        Ok(existe.is_some())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
#[pyo3(signature = (ruta, fecha_iso, efectivo_declarado, notas, usuario, hora))]
pub fn cierre_registrar(
    py: Python<'_>,
    ruta: &str,
    fecha_iso: &str,
    efectivo_declarado: f64,
    notas: &str,
    usuario: &str,
    hora: &str,
) -> PyResult<Py<PyDict>> {
    let resultado = db::escribir(ruta, |tx| {
        let existe: Option<i64> = tx
            .query_row(
                "SELECT 1 FROM cierres WHERE fecha = ? LIMIT 1",
                [fecha_iso],
                |fila| fila.get::<_, i64>(0),
            )
            .optional()
            .map_err(db::error_sqlite)?;
        if existe.is_some() {
            return Err(Error::Validacion(
                "Ese día ya tiene un cierre guardado.".to_string(),
            ));
        }
        let resultado = arqueo_db::calcular_en_transaccion(
            tx, fecha_iso, fecha_iso, None, false,
        )?;
        let total_cents: i128 = resultado.medios.values().sum();
        let efectivo_cents = resultado.medios.get("efectivo").copied().unwrap_or(0);
        let total_esperado = desde_centavos(total_cents);
        let efectivo_esperado = desde_centavos(efectivo_cents);
        let diff_cents = centavos(efectivo_declarado) - efectivo_cents;
        let diferencia = desde_centavos(diff_cents);
        let sobrante = diferencia.max(0.0);
        let faltante = (-diferencia).max(0.0);
        let notas_limpias = notas.trim();
        let usuario_limpio = usuario.trim();
        let medios = medios_texto(&resultado.medios);
        let cantidad_ventas = resultado.cantidad_ventas as i64;
        let cambios = tx
            .execute(
                "INSERT INTO cierres(fecha, hora, cantidad_ventas, total_esperado, \
                 efectivo_esperado, declarado, diferencia, sobrante, faltante, notas, medios, usuario) \
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rusqlite::params![
                    fecha_iso,
                    hora,
                    cantidad_ventas.to_string(),
                    formatear_dos(total_esperado),
                    formatear_dos(efectivo_esperado),
                    formatear_dos(efectivo_declarado),
                    formatear_dos(diferencia),
                    formatear_dos(sobrante),
                    formatear_dos(faltante),
                    notas_limpias,
                    medios,
                    usuario_limpio,
                ],
            )
            .map_err(|error| Error::Sqlite(error.to_string()))?;
        if cambios != 1 {
            return Err(Error::Negocio("No se pudo guardar el cierre.".to_string()));
        }
        Ok((
            hora.to_string(),
            cantidad_ventas,
            total_esperado,
            efectivo_esperado,
            efectivo_declarado,
            diferencia,
            sobrante,
            faltante,
            notas_limpias.to_string(),
            medios,
            usuario_limpio.to_string(),
        ))
    })
    .map_err(|error| error.a_pyerr(py))?;
    let salida = PyDict::new(py);
    salida.set_item("fecha", fecha_iso)?;
    salida.set_item("hora", resultado.0)?;
    salida.set_item("cantidad_ventas", resultado.1)?;
    salida.set_item("total_esperado", resultado.2)?;
    salida.set_item("efectivo_esperado", resultado.3)?;
    salida.set_item("declarado", resultado.4)?;
    salida.set_item("diferencia", resultado.5)?;
    salida.set_item("sobrante", resultado.6)?;
    salida.set_item("faltante", resultado.7)?;
    salida.set_item("notas", resultado.8)?;
    salida.set_item("medios", resultado.9)?;
    salida.set_item("usuario", resultado.10)?;
    Ok(salida.unbind())
}

fn campo<'py>(datos: &Bound<'py, PyDict>, clave: &str) -> PyResult<Bound<'py, PyAny>> {
    datos
        .get_item(clave)?
        .ok_or_else(|| pyo3::exceptions::PyKeyError::new_err(clave.to_string()))
}

const COLUMNAS_CIERRE: [&str; 12] = [
    "fecha",
    "hora",
    "cantidad_ventas",
    "total_esperado",
    "efectivo_esperado",
    "declarado",
    "diferencia",
    "sobrante",
    "faltante",
    "notas",
    "medios",
    "usuario",
];

fn dict_cierre<'py>(
    py: Python<'py>,
    valores: &[Value],
) -> Option<(String, String, PyResult<Bound<'py, PyDict>>)> {
    let fecha_iso = python_str_valor(&valores[0]);
    let fecha_legible = fecha::formatear_dmy_iso(&fecha_iso)?;
    let hora = python_str_valor(&valores[1]);
    let diccionario = PyDict::new(py);
    let resultado = (|| -> PyResult<()> {
        for (indice, columna) in COLUMNAS_CIERRE.iter().enumerate() {
            if *columna == "fecha" {
                diccionario.set_item(*columna, &fecha_legible)?;
            } else {
                diccionario.set_item(*columna, python_str_valor(&valores[indice]))?;
            }
        }
        Ok(())
    })();
    Some((fecha_iso, hora, resultado.map(|()| diccionario)))
}

fn consultar_cierres(tx: &Transaction<'_>) -> Result<Vec<Vec<Value>>, Error> {
    let mut sentencia = tx
        .prepare(
            "SELECT fecha, hora, cantidad_ventas, total_esperado, efectivo_esperado, \
             declarado, diferencia, sobrante, faltante, notas, medios, usuario \
             FROM cierres ORDER BY id",
        )
        .map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map([], |fila| fila_valores(fila, 12))
        .map_err(db::error_sqlite)?;
    let mut salida = Vec::new();
    for fila in filas {
        salida.push(fila.map_err(db::error_sqlite)?);
    }
    Ok(salida)
}

#[pyfunction]
pub fn cierre_repo_listar(py: Python<'_>, ruta: &str) -> PyResult<Py<PyList>> {
    let filas = db::leer(ruta, consultar_cierres).map_err(|error| error.a_pyerr(py))?;
    let mut convertidas = Vec::new();
    for valores in filas {
        if let Some((fecha_iso, hora, resultado)) = dict_cierre(py, &valores) {
            convertidas.push((fecha_iso, hora, resultado?));
        }
    }
    convertidas.sort_by(|a, b| a.0.cmp(&b.0).then(a.1.cmp(&b.1)));
    let lista = PyList::empty(py);
    for (_, _, diccionario) in convertidas {
        lista.append(diccionario)?;
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn cierre_repo_del_dia(py: Python<'_>, ruta: &str, dia_iso: &str) -> PyResult<Py<PyList>> {
    let filas = db::leer(ruta, consultar_cierres).map_err(|error| error.a_pyerr(py))?;
    let mut convertidas = Vec::new();
    for valores in filas {
        if let Some((fecha_iso, hora, resultado)) = dict_cierre(py, &valores)
            && fecha_iso == dia_iso
        {
            convertidas.push((fecha_iso, hora, resultado?));
        }
    }
    convertidas.sort_by(|a, b| a.0.cmp(&b.0).then(a.1.cmp(&b.1)));
    convertidas.reverse();
    let lista = PyList::empty(py);
    for (_, _, diccionario) in convertidas {
        lista.append(diccionario)?;
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn cierre_repo_agregar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<()> {
    let mut valores = Vec::with_capacity(12);
    for columna in COLUMNAS_CIERRE {
        valores.push(campo(datos, columna)?.extract::<String>()?);
    }
    db::escribir(ruta, |tx| {
        tx.execute(
            "INSERT INTO cierres(fecha, hora, cantidad_ventas, total_esperado, \
             efectivo_esperado, declarado, diferencia, sobrante, faltante, notas, medios, usuario) \
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
            ],
        )
        .map_err(db::error_sqlite)?;
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}
