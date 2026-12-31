use crate::cantidades::{conteo, redondear, stock_fila};
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use std::collections::{HashMap, HashSet};

type Entradas = Vec<(String, String)>;
type Saldos = HashMap<String, f64>;
type Cambio = (String, String, f64, f64, f64);
type Ajuste = (i64, String, f64, String);

#[pyfunction]
pub fn stock_recuento_diferencia(py: Python<'_>, stock: f64, texto: &str) -> PyResult<Option<f64>> {
    match conteo(py, "", texto) {
        Ok(n) => Ok(Some(redondear(py, n - redondear(py, stock.max(0.0))?)?)),
        Err(e) if e.is_instance_of::<PyValueError>(py) => Ok(None),
        Err(e) => Err(e),
    }
}

fn cambios(
    conexion: &Bound<'_, PyAny>,
    conteos: Entradas,
    esperados: Option<&Saldos>,
) -> PyResult<Vec<Cambio>> {
    let py = conexion.py();
    let mut vistos = HashSet::with_capacity(conteos.len());
    let mut salida = Vec::new();
    for (clave, texto) in &conteos {
        let codigo = clave.trim();
        if codigo.is_empty() {
            return Err(PyValueError::new_err(
                "El código del producto es obligatorio.",
            ));
        }
        if !vistos.insert(codigo) {
            return Err(PyValueError::new_err(format!(
                "El código {codigo} está repetido en el recuento."
            )));
        }
        let fila = conexion
            .call_method1(
                "execute",
                (
                    "SELECT nombre, stock_actual FROM productos WHERE codigo = ?",
                    (codigo,),
                ),
            )?
            .call_method0("fetchone")?;
        if fila.is_none() {
            return Err(PyValueError::new_err(format!(
                "No existe un producto con código {codigo}."
            )));
        }
        let anterior = stock_fila(&fila.get_item(1)?)?;
        let contado = conteo(py, codigo, texto)?;
        if esperados.is_some_and(|s| s.get(codigo) != Some(&anterior)) {
            return Err(PyValueError::new_err(format!(
                "Cambió el stock del producto {codigo}. Revisá el recuento y volvé a confirmar."
            )));
        }
        if anterior != contado {
            let nombre = fila.get_item(0)?.str()?.extract()?;
            salida.push((
                codigo.to_owned(),
                nombre,
                anterior,
                contado,
                redondear(py, contado - anterior)?,
            ));
        }
    }
    Ok(salida)
}

#[pyfunction]
pub fn stock_recuento_preparar(
    conexion: &Bound<'_, PyAny>,
    conteos: Entradas,
) -> PyResult<Vec<Cambio>> {
    cambios(conexion, conteos, None)
}

#[pyfunction(signature = (conexion, conteos, fecha, esperados=None))]
pub fn stock_recuento_aplicar(
    conexion: &Bound<'_, PyAny>,
    conteos: Entradas,
    fecha: &Bound<'_, PyAny>,
    esperados: Option<Saldos>,
) -> PyResult<Vec<Ajuste>> {
    if !conexion.getattr("in_transaction")?.is_truthy()? {
        return Err(PyRuntimeError::new_err(
            "El recuento requiere una transacción.",
        ));
    }
    let filas = cambios(conexion, conteos, esperados.as_ref())?;
    let iso = fecha.call_method1("strftime", ("%Y-%m-%d",))?;
    let motivo: String = fecha
        .call_method1("strftime", ("Recuento %d/%m/%Y",))?
        .extract()?;
    let mut ajustes = Vec::with_capacity(filas.len());
    for (codigo, _, _, contado, _) in filas {
        let actualizacion = conexion.call_method1(
            "execute",
            (
                "UPDATE productos SET stock_actual = ? WHERE codigo = ?",
                (contado, &codigo),
            ),
        )?;
        if actualizacion.getattr("rowcount")?.extract::<i64>()? != 1 {
            return Err(PyRuntimeError::new_err(
                "No se actualizó el stock del producto.",
            ));
        }
        let movimiento = conexion.call_method1("execute", (
            "INSERT INTO movimientos(fecha, codigo_producto, tipo, cantidad, motivo) VALUES (?, ?, 'Ajuste', ?, ?)",
            (&iso, &codigo, contado, &motivo)
        ))?;
        if movimiento.getattr("rowcount")?.extract::<i64>()? != 1 {
            return Err(PyRuntimeError::new_err(
                "No se registró el movimiento de stock.",
            ));
        }
        let id = movimiento.getattr("lastrowid")?.extract()?;
        ajustes.push((id, codigo, contado, motivo.clone()));
    }
    Ok(ajustes)
}
