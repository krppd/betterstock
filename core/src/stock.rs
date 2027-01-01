use crate::cantidades;
use crate::db;
use crate::decimal;
use crate::errores::Error;
use pyo3::prelude::*;
use rusqlite::Transaction;
use rusqlite::types::{Value, ValueRef};

const SALDO_MAXIMO: f64 = 999_999.999;
const ERROR_TOPE: &str = "El stock actual no puede superar 999.999,999 unidades.";

pub type MovimientoEntrada = (String, f64);
pub type ResultadoLote = (Vec<i64>, Vec<String>);

fn repr_texto(texto: &str) -> String {
    let mut salida = String::from("'");
    for caracter in texto.chars() {
        match caracter {
            '\\' => salida.push_str("\\\\"),
            '\'' => salida.push_str("\\'"),
            '\n' => salida.push_str("\\n"),
            '\r' => salida.push_str("\\r"),
            '\t' => salida.push_str("\\t"),
            otro => salida.push(otro),
        }
    }
    salida.push('\'');
    salida
}

fn tipo_desconocido(tipo: &str) -> Error {
    Error::Validacion(format!(
        "Tipo de movimiento desconocido: {}",
        repr_texto(tipo)
    ))
}

pub fn stock_fila_sqlite(valor: ValueRef<'_>) -> f64 {
    let numero = match valor {
        ValueRef::Null | ValueRef::Blob(_) => 0.0,
        ValueRef::Text(bytes) => {
            let texto = std::str::from_utf8(bytes).unwrap_or("");
            decimal::parse_f64(texto.trim(), false).unwrap_or(0.0)
        }
        ValueRef::Integer(valor) => valor as f64,
        ValueRef::Real(valor) => valor,
    };
    cantidades::redondear_valor(numero.max(0.0))
}

fn validar_saldo(saldo: f64) -> Result<f64, Error> {
    if !saldo.is_finite() {
        return Err(Error::Validacion(
            "El stock actual no es una cantidad válida.".to_string(),
        ));
    }
    if saldo < 0.0 {
        return Err(Error::Validacion(
            "El stock actual no puede ser negativa.".to_string(),
        ));
    }
    if saldo > SALDO_MAXIMO {
        return Err(Error::Validacion(ERROR_TOPE.to_string()));
    }
    Ok(saldo)
}

fn saldo_movimiento(
    tx: &Transaction<'_>,
    tipo: &str,
    codigo: &str,
    cantidad: f64,
) -> Result<f64, Error> {
    match tipo {
        "Ajuste" => Ok(cantidad),
        "Entrada" | "Salida" => {
            let stock = tx
                .query_row(
                    "SELECT stock_actual FROM productos WHERE codigo = ?",
                    [codigo],
                    |fila| fila.get::<_, Value>(0),
                )
                .ok();
            let Some(stock) = stock else {
                return Err(Error::ProductoNoEncontrado(codigo.to_string()));
            };
            let valor = match stock {
                Value::Null | Value::Blob(_) => 0.0,
                Value::Text(texto) => decimal::parse_f64(texto.trim(), false).unwrap_or(0.0),
                Value::Integer(valor) => valor as f64,
                Value::Real(valor) => valor,
            };
            let actual = cantidades::redondear_valor(valor.max(0.0));
            if tipo == "Salida" {
                if cantidad > actual {
                    return Err(Error::LimiteStock);
                }
                let resto = cantidades::redondear_valor(actual - cantidad);
                if resto > 0.0 { Ok(resto) } else { Ok(0.0) }
            } else {
                Ok(cantidades::redondear_valor(actual + cantidad))
            }
        }
        _ => Err(tipo_desconocido(tipo)),
    }
}

fn actualizar_stock(tx: &Transaction<'_>, codigo: &str, saldo: f64) -> Result<(), Error> {
    let cambios = tx
        .execute(
            "UPDATE productos SET stock_actual = ? WHERE codigo = ?",
            rusqlite::params![saldo, codigo],
        )
        .map_err(|_| Error::Negocio("No se pudo guardar el movimiento de stock.".to_string()))?;
    if cambios != 1 {
        return Err(Error::Negocio(
            "No se pudo guardar el movimiento de stock.".to_string(),
        ));
    }
    Ok(())
}

fn insertar_movimiento(
    tx: &Transaction<'_>,
    fecha_iso: &str,
    codigo: &str,
    tipo: &str,
    cantidad: f64,
    motivo: &str,
) -> Result<i64, Error> {
    let cambios = tx
        .execute(
            "INSERT INTO movimientos(fecha, codigo_producto, tipo, cantidad, motivo) \
             VALUES (?, ?, ?, ?, ?)",
            rusqlite::params![fecha_iso, codigo, tipo, cantidad, motivo],
        )
        .map_err(|_| Error::Negocio("No se pudo guardar el movimiento de stock.".to_string()))?;
    if cambios != 1 {
        return Err(Error::Negocio(
            "No se pudo guardar el movimiento de stock.".to_string(),
        ));
    }
    Ok(tx.last_insert_rowid())
}

pub fn movimiento_en_transaccion(
    tx: &Transaction<'_>,
    tipo: &str,
    codigo: &str,
    cantidad: f64,
    fecha_iso: &str,
    motivo: &str,
) -> Result<i64, Error> {
    match tipo {
        "Ajuste" | "Entrada" | "Salida" => {}
        _ => return Err(tipo_desconocido(tipo)),
    }
    let cantidad = cantidades::redondear_valor(cantidad);
    if tipo == "Ajuste" {
        if cantidad < 0.0 {
            return Err(Error::Validacion(
                "La cantidad no puede ser negativa.".to_string(),
            ));
        }
    } else if cantidad <= 0.0 {
        return Err(Error::Validacion(
            "La cantidad debe ser mayor a 0.".to_string(),
        ));
    }
    let saldo = validar_saldo(saldo_movimiento(tx, tipo, codigo, cantidad)?)?;
    actualizar_stock(tx, codigo, saldo)?;
    insertar_movimiento(tx, fecha_iso, codigo, tipo, cantidad, motivo)
}

pub fn aplicar_lote_en_transaccion(
    tx: &Transaction<'_>,
    tipo: &str,
    fecha_iso: &str,
    motivo: &str,
    movimientos: &[(String, f64)],
    continuar_faltantes: bool,
) -> Result<ResultadoLote, Error> {
    let salida = match tipo {
        "Salida" => true,
        "Entrada" => false,
        _ => return Err(tipo_desconocido(tipo)),
    };
    let mut ids = Vec::with_capacity(movimientos.len());
    let mut faltantes = Vec::new();
    for (codigo, cantidad) in movimientos {
        let cantidad = cantidades::redondear_valor(*cantidad);
        if cantidad <= 0.0 {
            return Err(Error::Validacion(
                "La cantidad debe ser mayor a 0.".to_string(),
            ));
        }
        let stock = tx
            .query_row(
                "SELECT stock_actual FROM productos WHERE codigo = ?",
                [codigo],
                |fila| fila.get::<_, Value>(0),
            )
            .ok();
        let Some(stock) = stock else {
            if continuar_faltantes {
                faltantes.push(codigo.clone());
                continue;
            }
            return Err(Error::ProductoNoEncontrado(codigo.clone()));
        };
        let valor = match stock {
            Value::Null | Value::Blob(_) => 0.0,
            Value::Text(texto) => decimal::parse_f64(texto.trim(), false).unwrap_or(0.0),
            Value::Integer(valor) => valor as f64,
            Value::Real(valor) => valor,
        };
        let actual = cantidades::redondear_valor(valor.max(0.0));
        let saldo = if salida {
            if cantidad > actual {
                return Err(Error::LimiteStock);
            }
            let resto = cantidades::redondear_valor(actual - cantidad);
            if resto > 0.0 { resto } else { 0.0 }
        } else {
            cantidades::redondear_valor(actual + cantidad)
        };
        let saldo = validar_saldo(saldo)?;
        actualizar_stock(tx, codigo, saldo)?;
        let id = insertar_movimiento(tx, fecha_iso, codigo, tipo, cantidad, motivo)?;
        ids.push(id);
    }
    Ok((ids, faltantes))
}

pub fn registrar(
    ruta: &str,
    tipo: &str,
    codigo: &str,
    cantidad: f64,
    fecha_iso: &str,
    motivo: &str,
) -> Result<i64, Error> {
    db::escribir(ruta, |tx| {
        movimiento_en_transaccion(tx, tipo, codigo, cantidad, fecha_iso, motivo)
    })
}

pub fn aplicar(
    ruta: &str,
    tipo: &str,
    fecha_iso: &str,
    motivo: &str,
    movimientos: Vec<MovimientoEntrada>,
    continuar_faltantes: bool,
) -> Result<ResultadoLote, Error> {
    db::escribir(ruta, |tx| {
        aplicar_lote_en_transaccion(
            tx,
            tipo,
            fecha_iso,
            motivo,
            &movimientos,
            continuar_faltantes,
        )
    })
}

#[pyfunction]
#[pyo3(signature = (ruta, tipo, fecha_iso, motivo, movimientos, continuar_faltantes=false))]
pub fn stock_movimientos_aplicar(
    py: Python<'_>,
    ruta: &str,
    tipo: &str,
    fecha_iso: &str,
    motivo: &str,
    movimientos: Vec<MovimientoEntrada>,
    continuar_faltantes: bool,
) -> PyResult<ResultadoLote> {
    aplicar(
        ruta,
        tipo,
        fecha_iso,
        motivo,
        movimientos,
        continuar_faltantes,
    )
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn stock_movimiento_registrar(
    py: Python<'_>,
    ruta: &str,
    tipo: &str,
    codigo: &str,
    cantidad: f64,
    fecha_iso: &str,
    motivo: &str,
) -> PyResult<i64> {
    registrar(ruta, tipo, codigo, cantidad, fecha_iso, motivo).map_err(|error| error.a_pyerr(py))
}
