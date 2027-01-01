use crate::db;
use crate::decimal;
use crate::dinero::redondear;
use crate::errores::Error;
use crate::venta_dominio::AVISO_CUENTA;
use crate::ventas_db;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyTuple};
use rusqlite::Transaction;
use std::collections::HashMap;

const PREFIJO_COMODIN: &str = "COMODIN-";
const PREFIJO_MOVIMIENTO: &str = "Devolución venta";

type ItemProcesado = (String, f64, f64, f64);
pub type Resultado = (i64, i64, f64, Vec<ItemProcesado>);

struct ItemCrudo {
    codigo: String,
    cantidad: f64,
    precio: Option<f64>,
}

fn texto_recortado(valor: &Bound<'_, PyAny>) -> PyResult<String> {
    if let Ok(texto) = valor.extract::<String>() {
        return Ok(texto.trim().to_string());
    }
    let texto: String = valor.str()?.extract()?;
    Ok(texto.trim().to_string())
}

fn a_float(valor: &Bound<'_, PyAny>) -> Result<f64, Error> {
    if let Ok(texto) = valor.extract::<String>() {
        let limpio = texto.trim();
        return decimal::parse_f64(limpio, false).ok_or_else(|| {
            Error::Validacion(format!("could not convert string to float: {texto:?}"))
        });
    }
    if let Ok(numero) = valor.extract::<f64>() {
        return Ok(numero);
    }
    Err(Error::Validacion(
        "La cantidad o el precio de la devolución no son válidos.".to_string(),
    ))
}

fn valor_opcional_float(valor: &Bound<'_, PyAny>) -> Result<Option<f64>, Error> {
    if valor.is_none() {
        Ok(None)
    } else {
        a_float(valor).map(Some)
    }
}

fn codigo_dict(item: &Bound<'_, PyAny>) -> PyResult<String> {
    let mut valor = item.call_method1("get", ("codigo_producto",))?;
    if !valor.is_truthy()? {
        valor = item.call_method1("get", ("codigo",))?;
    }
    if !valor.is_truthy()? {
        return Ok(String::new());
    }
    texto_recortado(&valor)
}

fn codigo_objeto(item: &Bound<'_, PyAny>) -> PyResult<String> {
    if let Some(valor) = item.getattr_opt("codigo_producto")? {
        return texto_recortado(&valor);
    }
    if let Some(valor) = item.getattr_opt("codigo")? {
        return texto_recortado(&valor);
    }
    Ok(String::new())
}

fn extraer_item(item: &Bound<'_, PyAny>) -> PyResult<Result<ItemCrudo, Error>> {
    let (codigo, cantidad, precio) = if item.is_instance_of::<PyDict>() {
        let codigo = codigo_dict(item)?;
        let cantidad_valor = item.call_method1("get", ("cantidad", 0))?;
        let cantidad = match a_float(&cantidad_valor) {
            Ok(valor) => valor,
            Err(error) => return Ok(Err(error)),
        };
        let precio_valor = item.call_method1("get", ("precio_unitario",))?;
        let precio = match valor_opcional_float(&precio_valor) {
            Ok(valor) => valor,
            Err(error) => return Ok(Err(error)),
        };
        (codigo, cantidad, precio)
    } else if item.is_instance_of::<PyList>() || item.is_instance_of::<PyTuple>() {
        let codigo = texto_recortado(&item.get_item(0)?)?;
        let cantidad = match a_float(&item.get_item(1)?) {
            Ok(valor) => valor,
            Err(error) => return Ok(Err(error)),
        };
        let precio = if item.len()? > 2 {
            match valor_opcional_float(&item.get_item(2)?) {
                Ok(valor) => valor,
                Err(error) => return Ok(Err(error)),
            }
        } else {
            None
        };
        (codigo, cantidad, precio)
    } else {
        let codigo = codigo_objeto(item)?;
        let cantidad = match item.getattr_opt("cantidad")? {
            Some(valor) => match a_float(&valor) {
                Ok(valor) => valor,
                Err(error) => return Ok(Err(error)),
            },
            None => 0.0,
        };
        let precio = match item.getattr_opt("precio_unitario")? {
            Some(valor) if !valor.is_none() => match a_float(&valor) {
                Ok(valor) => Some(valor),
                Err(error) => return Ok(Err(error)),
            },
            _ => None,
        };
        (codigo, cantidad, precio)
    };
    Ok(Ok(ItemCrudo {
        codigo,
        cantidad,
        precio,
    }))
}

fn normalizar(
    item: ItemCrudo,
    vendidos: &HashMap<String, f64>,
    precios: &HashMap<String, f64>,
    identificador: &str,
) -> Result<ItemProcesado, Error> {
    if item.codigo.is_empty() {
        return Err(Error::Validacion(
            "El ítem a devolver no tiene código de producto.".to_string(),
        ));
    }
    let precio = match item.precio {
        Some(valor) => valor,
        None => *precios.get(&item.codigo).unwrap_or(&0.0),
    };
    let cantidad = item.cantidad;
    let subtotal = redondear(cantidad * precio, 2);
    if !cantidad.is_finite() || !precio.is_finite() || !subtotal.is_finite() {
        return Err(Error::Validacion(
            "La cantidad o el precio de la devolución no son válidos.".to_string(),
        ));
    }
    if !vendidos.contains_key(&item.codigo) {
        return Err(Error::Validacion(format!(
            "El artículo '{}' no pertenece a la venta {identificador}.",
            item.codigo
        )));
    }
    if cantidad <= 0.0 {
        return Err(Error::Validacion(
            "La cantidad a devolver debe ser mayor a 0.".to_string(),
        ));
    }
    Ok((item.codigo, cantidad, precio, subtotal))
}

fn cantidades_devueltas_en(
    tx: &Transaction<'_>,
    venta_id: i64,
) -> Result<HashMap<String, f64>, Error> {
    let mut sentencia = tx
        .prepare(
            "SELECT di.codigo_producto, SUM(di.cantidad) as total_devuelto \
             FROM devolucion_items di \
             JOIN devoluciones d ON d.id = di.devolucion_id \
             WHERE d.venta_id = ? AND d.anulada = 0 \
             GROUP BY di.codigo_producto",
        )
        .map_err(|_| Error::Negocio("No se pudo guardar la devolución.".to_string()))?;
    let filas = sentencia
        .query_map([venta_id], |fila| {
            let codigo = fila
                .get::<_, String>(0)
                .map_err(|error| rusqlite::Error::ToSqlConversionFailure(Box::new(error)))?;
            let total = fila.get::<_, rusqlite::types::Value>(1)?;
            Ok((codigo, total))
        })
        .map_err(|_| Error::Negocio("No se pudo guardar la devolución.".to_string()))?;
    let mut devueltos = HashMap::new();
    for fila in filas {
        let (codigo, total) =
            fila.map_err(|_| Error::Negocio("No se pudo guardar la devolución.".to_string()))?;
        let valor = match total {
            rusqlite::types::Value::Null => 0.0,
            rusqlite::types::Value::Integer(valor) => valor as f64,
            rusqlite::types::Value::Real(valor) => valor,
            rusqlite::types::Value::Text(texto) => {
                decimal::parse_f64(&texto, false).ok_or_else(|| {
                    Error::Validacion(format!("could not convert string to float: {texto:?}"))
                })?
            }
            rusqlite::types::Value::Blob(bytes) => {
                let texto = std::str::from_utf8(&bytes)
                    .map_err(|error| Error::Validacion(format!("utf-8: {error}")))?;
                decimal::parse_f64(texto.trim(), false).ok_or_else(|| {
                    Error::Validacion(format!("could not convert string to float: {texto:?}"))
                })?
            }
        };
        devueltos.insert(codigo, valor);
    }
    Ok(devueltos)
}

fn ejecutar_escritura(
    tx: &Transaction<'_>,
    sql: &str,
    parametros: &[&dyn rusqlite::ToSql],
    mensaje_fila: &str,
) -> Result<i64, Error> {
    match tx.execute(sql, parametros) {
        Ok(1) => Ok(tx.last_insert_rowid()),
        Ok(_) => Err(Error::Negocio(mensaje_fila.to_string())),
        Err(_) => Err(Error::Negocio(
            "No se pudo guardar la devolución.".to_string(),
        )),
    }
}

pub fn registrar(
    ruta: &str,
    identificador: &Bound<'_, PyAny>,
    items: &Bound<'_, PyAny>,
    fecha_iso: &str,
    hora: &str,
    usuario: &str,
    motivo: &str,
) -> PyResult<Resultado> {
    let py = identificador.py();
    let motivo_limpio = motivo.trim().to_string();
    if motivo_limpio.is_empty() {
        return Err(
            Error::Validacion("El motivo de la devolución es obligatorio.".to_string()).a_pyerr(py),
        );
    }
    let identificador_texto: String = identificador.str()?.extract()?;
    let resultado = db::escribir(ruta, |tx| {
        let Some(venta) = ventas_db::fila_venta(tx, &identificador_texto)? else {
            return Err(Error::Validacion(format!(
                "No se encontró la venta {identificador_texto}."
            )));
        };
        if venta.estado.trim().to_lowercase() == "anulada" {
            return Err(Error::Validacion(
                "No se puede devolver una venta anulada.".to_string(),
            ));
        }
        if venta.requiere_cuenta {
            return Err(Error::Validacion(AVISO_CUENTA.to_string()));
        }
        let id_numerico_venta = venta.id.unwrap_or_default();
        let mut vendidos: HashMap<String, f64> = HashMap::new();
        let mut precios: HashMap<String, f64> = HashMap::new();
        for renglon in &venta.detalle {
            let codigo = renglon.codigo.clone();
            let cantidad = renglon.cantidad;
            let acumulado = *vendidos.get(&codigo).unwrap_or(&0.0) + cantidad;
            vendidos.insert(codigo.clone(), acumulado);
            if let std::collections::hash_map::Entry::Vacant(entrada) = precios.entry(codigo) {
                let precio = if cantidad != 0.0 {
                    redondear(renglon.subtotal() / cantidad, 2)
                } else {
                    renglon.precio_unitario
                };
                entrada.insert(precio);
            }
        }
        let mut devueltos = cantidades_devueltas_en(tx, id_numerico_venta)?;
        let iterador = items
            .try_iter()
            .map_err(|error| Error::Validacion(error.to_string()))?;
        let mut procesados: Vec<ItemProcesado> = Vec::new();
        let mut cantidad_items = 0usize;
        for item in iterador {
            let item = item.map_err(|error| Error::Validacion(error.to_string()))?;
            let crudo =
                extraer_item(&item).map_err(|error| Error::Validacion(error.to_string()))??;
            cantidad_items += 1;
            let (codigo, cantidad, precio, subtotal) =
                normalizar(crudo, &vendidos, &precios, &identificador_texto)?;
            let disponible = redondear(
                *vendidos.get(&codigo).unwrap_or(&0.0) - *devueltos.get(&codigo).unwrap_or(&0.0),
                4,
            );
            if cantidad > disponible {
                return Err(Error::Validacion(format!(
                    "No se puede devolver más cantidad de la vendida para el producto '{codigo}'."
                )));
            }
            *devueltos.entry(codigo.clone()).or_insert(0.0) += cantidad;
            procesados.push((codigo, cantidad, precio, subtotal));
        }
        if cantidad_items == 0 {
            return Err(Error::Validacion(
                "No se indicaron ítems para devolver.".to_string(),
            ));
        }
        let mut suma = 0.0;
        for (_, _, _, subtotal) in &procesados {
            suma += *subtotal;
        }
        let total_devolucion = redondear(suma, 2);
        let devolucion_id = ejecutar_escritura(
            tx,
            "INSERT INTO devoluciones(venta_id, fecha, hora, usuario, total, anulada, motivo) \
             VALUES (?, ?, ?, ?, ?, 0, ?)",
            &[
                &id_numerico_venta,
                &fecha_iso,
                &hora,
                &usuario,
                &total_devolucion,
                &motivo_limpio,
            ],
            "No se registró la devolución.",
        )?;
        let texto_movimiento =
            format!("{PREFIJO_MOVIMIENTO} {identificador_texto}: {motivo_limpio}");
        for (codigo, cantidad, precio, subtotal) in &procesados {
            ejecutar_escritura(
                tx,
                "INSERT INTO devolucion_items(devolucion_id, codigo_producto, cantidad, \
                 precio_unitario, subtotal) VALUES (?, ?, ?, ?, ?)",
                &[&devolucion_id, codigo, cantidad, precio, subtotal],
                "No se registró el detalle de la devolución.",
            )?;
            if codigo.starts_with(PREFIJO_COMODIN) {
                continue;
            }
            match tx.execute(
                "UPDATE productos SET stock_actual = stock_actual + ? WHERE codigo = ?",
                rusqlite::params![cantidad, codigo],
            ) {
                Ok(1) => {}
                Ok(_) => {
                    return Err(Error::Negocio(format!(
                        "No se restituyó el stock de {codigo}."
                    )));
                }
                Err(_) => {
                    return Err(Error::Negocio(
                        "No se pudo guardar la devolución.".to_string(),
                    ));
                }
            }
            match tx.execute(
                "INSERT INTO movimientos(fecha, codigo_producto, tipo, cantidad, motivo) \
                 VALUES (?, ?, 'Entrada', ?, ?)",
                rusqlite::params![fecha_iso, codigo, cantidad, &texto_movimiento],
            ) {
                Ok(1) => {}
                Ok(_) => {
                    return Err(Error::Negocio(
                        "No se registró el movimiento de la devolución.".to_string(),
                    ));
                }
                Err(_) => {
                    return Err(Error::Negocio(
                        "No se pudo guardar la devolución.".to_string(),
                    ));
                }
            }
        }
        Ok((
            devolucion_id,
            id_numerico_venta,
            total_devolucion,
            procesados,
        ))
    });
    resultado.map_err(|error| error.a_pyerr(py))
}

pub fn cantidades_devueltas(
    ruta: &str,
    identificador: &str,
) -> Result<HashMap<String, f64>, Error> {
    db::leer(ruta, |tx| {
        let Some(venta) = ventas_db::fila_venta_con(tx, identificador, true)? else {
            return Ok(HashMap::new());
        };
        cantidades_devueltas_en(tx, venta.id.unwrap_or_default())
    })
}

#[pyfunction]
pub fn devolucion_registrar(
    ruta: &str,
    identificador: &Bound<'_, PyAny>,
    items: &Bound<'_, PyAny>,
    fecha_iso: &str,
    hora: &str,
    usuario: &str,
    motivo: &str,
) -> PyResult<Resultado> {
    registrar(ruta, identificador, items, fecha_iso, hora, usuario, motivo)
}

#[pyfunction]
pub fn devolucion_cantidades_devueltas(
    py: Python<'_>,
    ruta: &str,
    identificador: &Bound<'_, PyAny>,
) -> PyResult<HashMap<String, f64>> {
    let texto: String = identificador.str()?.extract()?;
    cantidades_devueltas(ruta, &texto).map_err(|error| error.a_pyerr(py))
}
