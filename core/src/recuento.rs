use crate::cantidades::{self, conteo};
use crate::db;
use crate::errores::Error;
use crate::stock::stock_fila_sqlite;
use pyo3::prelude::*;
use rusqlite::Transaction;
use rusqlite::types::{Value, ValueRef};
use std::collections::{HashMap, HashSet};

type Entradas = Vec<(String, String)>;
type Saldos = HashMap<String, f64>;
type Cambio = (String, String, f64, f64, f64);
type Ajuste = (i64, String, f64, String);

pub fn diferencia(stock: f64, texto: &str) -> Option<f64> {
    match conteo("", texto) {
        Ok(n) => Some(cantidades::redondear_valor(
            n - cantidades::redondear_valor(stock.max(0.0)),
        )),
        Err(Error::Validacion(_)) => None,
        Err(_) => None,
    }
}

fn cambios(
    tx: &Transaction<'_>,
    conteos: &[(String, String)],
    esperados: Option<&Saldos>,
) -> Result<Vec<Cambio>, Error> {
    let mut vistos = HashSet::with_capacity(conteos.len());
    let mut salida = Vec::new();
    for (clave, texto) in conteos {
        let codigo = clave.trim();
        if codigo.is_empty() {
            return Err(Error::Validacion(
                "El código del producto es obligatorio.".to_string(),
            ));
        }
        if !vistos.insert(codigo.to_string()) {
            return Err(Error::Validacion(format!(
                "El código {codigo} está repetido en el recuento."
            )));
        }
        let fila = tx
            .query_row(
                "SELECT nombre, stock_actual FROM productos WHERE codigo = ?",
                [codigo],
                |fila| Ok((fila.get::<_, Value>(0)?, fila.get::<_, Value>(1)?)),
            )
            .ok();
        let Some((nombre_valor, stock_valor)) = fila else {
            return Err(Error::Validacion(format!(
                "No existe un producto con código {codigo}."
            )));
        };
        let nombre = match nombre_valor {
            Value::Text(texto) => texto,
            Value::Integer(valor) => valor.to_string(),
            Value::Real(valor) => valor.to_string(),
            _ => String::new(),
        };
        let anterior = match &stock_valor {
            Value::Text(texto) => stock_fila_sqlite(ValueRef::Text(texto.as_bytes())),
            Value::Integer(valor) => stock_fila_sqlite(ValueRef::Integer(*valor)),
            Value::Real(valor) => stock_fila_sqlite(ValueRef::Real(*valor)),
            Value::Blob(bytes) => stock_fila_sqlite(ValueRef::Blob(bytes)),
            Value::Null => stock_fila_sqlite(ValueRef::Null),
        };
        let contado = conteo(codigo, texto)?;
        if esperados.is_some_and(|s| s.get(codigo) != Some(&anterior)) {
            return Err(Error::Validacion(format!(
                "Cambió el stock del producto {codigo}. Revisá el recuento y volvé a confirmar."
            )));
        }
        if anterior != contado {
            salida.push((
                codigo.to_owned(),
                nombre,
                anterior,
                contado,
                cantidades::redondear_valor(contado - anterior),
            ));
        }
    }
    Ok(salida)
}

pub fn preparar(ruta: &str, conteos: &[(String, String)]) -> Result<Vec<Cambio>, Error> {
    db::leer(ruta, |tx| cambios(tx, conteos, None))
}

fn motivo_recuento(fecha_iso: &str) -> String {
    let partes: Vec<&str> = fecha_iso.split('-').collect();
    if partes.len() == 3 && partes[0].len() == 4 && partes[1].len() == 2 && partes[2].len() == 2 {
        return format!("Recuento {}/{}/{}", partes[2], partes[1], partes[0]);
    }
    format!("Recuento {fecha_iso}")
}

pub fn aplicar(
    ruta: &str,
    conteos: &[(String, String)],
    fecha_iso: &str,
    esperados: Option<&Saldos>,
) -> Result<Vec<Ajuste>, Error> {
    let motivo = motivo_recuento(fecha_iso);
    db::escribir(ruta, |tx| {
        let filas = cambios(tx, conteos, esperados)?;
        let mut ajustes = Vec::with_capacity(filas.len());
        for (codigo, _, _, contado, _) in filas {
            let cambios = tx
                .execute(
                    "UPDATE productos SET stock_actual = ? WHERE codigo = ?",
                    rusqlite::params![contado, codigo],
                )
                .map_err(|_| {
                    Error::Negocio("No se pudo completar el recuento. Revisá el stock.".to_string())
                })?;
            if cambios != 1 {
                return Err(Error::Negocio(
                    "No se pudo completar el recuento. Revisá el stock.".to_string(),
                ));
            }
            let cambios = tx
                .execute(
                    "INSERT INTO movimientos(fecha, codigo_producto, tipo, cantidad, motivo) \
                     VALUES (?, ?, 'Ajuste', ?, ?)",
                    rusqlite::params![fecha_iso, codigo, contado, motivo],
                )
                .map_err(|_| {
                    Error::Negocio("No se pudo completar el recuento. Revisá el stock.".to_string())
                })?;
            if cambios != 1 {
                return Err(Error::Negocio(
                    "No se pudo completar el recuento. Revisá el stock.".to_string(),
                ));
            }
            let id = tx.last_insert_rowid();
            ajustes.push((id, codigo, contado, motivo.clone()));
        }
        Ok(ajustes)
    })
}

#[pyfunction]
pub fn stock_recuento_diferencia(stock: f64, texto: &str) -> Option<f64> {
    diferencia(stock, texto)
}

#[pyfunction]
pub fn stock_recuento_preparar(
    py: Python<'_>,
    ruta: &str,
    conteos: Entradas,
) -> PyResult<Vec<Cambio>> {
    preparar(ruta, &conteos).map_err(|error| error.a_pyerr(py))
}

#[pyfunction(signature = (ruta, conteos, fecha_iso, esperados=None))]
pub fn stock_recuento_aplicar(
    py: Python<'_>,
    ruta: &str,
    conteos: Entradas,
    fecha_iso: &str,
    esperados: Option<Saldos>,
) -> PyResult<Vec<Ajuste>> {
    aplicar(ruta, &conteos, fecha_iso, esperados.as_ref()).map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn stock_conteos_normalizar(textos: Vec<String>) -> Vec<(Option<f64>, bool)> {
    let mut salida = Vec::with_capacity(textos.len());
    for texto in textos {
        let limpio = texto.trim();
        if let Some(valor) = cantidades::milesimas(limpio) {
            salida.push((Some(f64::from(valor) / 1000.0), false));
        } else if cantidades::es_cantidad_texto(limpio) {
            salida.push((Some(cantidades::redondear_texto(limpio)), false));
        } else {
            salida.push((None, cantidades::redondear_texto(limpio) < 0.0));
        }
    }
    salida
}
