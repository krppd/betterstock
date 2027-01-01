use crate::cantidades;
use crate::codigo_db::{self, MENSAJE_CODIGO_INVALIDO};
use crate::db;
use crate::decimal;
use crate::dinero::redondear;
use crate::errores::Error;
use crate::stock;
use crate::venta_dominio::{AVISO_CUENTA, es_codigo_comodin};
use crate::ventas_db;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyTuple};
use rusqlite::Transaction;
use std::collections::HashMap;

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

fn a_float(valor: &Bound<'_, PyAny>) -> PyResult<f64> {
    if let Ok(texto) = valor.extract::<String>() {
        let limpio = texto.trim();
        return decimal::parse_f64(limpio, false).ok_or_else(|| {
            PyValueError::new_err(format!("could not convert string to float: {texto:?}"))
        });
    }
    if let Ok(numero) = valor.extract::<f64>() {
        return Ok(numero);
    }
    Err(PyValueError::new_err(
        "La cantidad o el precio de la devolución no son válidos.",
    ))
}

fn valor_opcional_float(valor: &Bound<'_, PyAny>) -> PyResult<Option<f64>> {
    if valor.is_none() {
        Ok(None)
    } else {
        a_float(valor).map(Some)
    }
}

fn extraer_item(item: &Bound<'_, PyAny>) -> PyResult<ItemCrudo> {
    let (codigo, cantidad, precio) =
        if item.is_instance_of::<PyList>() || item.is_instance_of::<PyTuple>() {
            (
                Some(item.get_item(0)?),
                Some(item.get_item(1)?),
                (item.len()? > 2).then(|| item.get_item(2)).transpose()?,
            )
        } else {
            let campo = |nombre: &str| match item.cast::<PyDict>() {
                Ok(dict) => dict.get_item(nombre),
                Err(_) => item.getattr_opt(nombre),
            };
            let codigo = match campo("codigo_producto")? {
                Some(valor) if valor.is_truthy()? => Some(valor),
                _ => campo("codigo")?,
            };
            (codigo, campo("cantidad")?, campo("precio_unitario")?)
        };
    Ok(ItemCrudo {
        codigo: match codigo {
            Some(valor) if !valor.is_none() => texto_recortado(&valor)?,
            _ => String::new(),
        },
        cantidad: cantidad
            .as_ref()
            .map(a_float)
            .transpose()?
            .unwrap_or_default(),
        precio: precio
            .as_ref()
            .map(valor_opcional_float)
            .transpose()?
            .flatten(),
    })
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
    let cantidad = cantidades::redondear_valor(item.cantidad);
    let subtotal = redondear(cantidad * precio, 2);
    if !item.cantidad.is_finite() || !precio.is_finite() || !subtotal.is_finite() {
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

fn registrar_en_tx(
    tx: &Transaction<'_>,
    identificador_texto: &str,
    items: Vec<ItemCrudo>,
    fecha_iso: &str,
    hora: &str,
    usuario: &str,
    motivo: &str,
) -> Result<Resultado, Error> {
    let motivo_limpio = motivo.trim().to_string();
    if motivo_limpio.is_empty() {
        return Err(Error::Validacion(
            "El motivo de la devolución es obligatorio.".to_string(),
        ));
    }
    let Some(venta) = ventas_db::fila_venta(tx, identificador_texto)? else {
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
    let mut procesados = Vec::with_capacity(items.len());
    for crudo in items {
        let (codigo, cantidad, precio, subtotal) =
            normalizar(crudo, &vendidos, &precios, identificador_texto)?;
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
    if procesados.is_empty() {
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
    let texto_movimiento = format!("{PREFIJO_MOVIMIENTO} {identificador_texto}: {motivo_limpio}");
    for (codigo, cantidad, precio, subtotal) in &procesados {
        ejecutar_escritura(
            tx,
            "INSERT INTO devolucion_items(devolucion_id, codigo_producto, cantidad, \
             precio_unitario, subtotal) VALUES (?, ?, ?, ?, ?)",
            &[&devolucion_id, codigo, cantidad, precio, subtotal],
            "No se registró el detalle de la devolución.",
        )?;
        if es_codigo_comodin(codigo) {
            continue;
        }
        stock::movimiento_en_transaccion(
            tx,
            "Entrada",
            codigo,
            *cantidad,
            fecha_iso,
            &texto_movimiento,
        )?;
    }
    Ok((
        devolucion_id,
        id_numerico_venta,
        total_devolucion,
        procesados,
    ))
}

fn registrar(
    ruta: &str,
    identificador_texto: &str,
    items: Vec<ItemCrudo>,
    fecha_iso: &str,
    hora: &str,
    usuario: &str,
    motivo: &str,
) -> Result<Resultado, Error> {
    db::escribir(ruta, |tx| {
        registrar_en_tx(
            tx,
            identificador_texto,
            items,
            fecha_iso,
            hora,
            usuario,
            motivo,
        )
    })
}

#[allow(clippy::too_many_arguments)]
fn registrar_con_codigo(
    ruta: &str,
    codigo: &str,
    identificador_texto: &str,
    items: Vec<ItemCrudo>,
    fecha_iso: &str,
    hora: &str,
    usuario: &str,
    motivo: &str,
) -> Result<(String, Resultado), Error> {
    db::escribir(ruta, |tx| {
        let Some(etiqueta) = codigo_db::validar_en_tx(tx, codigo)? else {
            return Err(Error::Validacion(MENSAJE_CODIGO_INVALIDO.to_string()));
        };
        let resultado = registrar_en_tx(
            tx,
            identificador_texto,
            items,
            fecha_iso,
            hora,
            usuario,
            motivo,
        )?;
        Ok((etiqueta, resultado))
    })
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

fn extraer_items(items: &Bound<'_, PyAny>) -> PyResult<Vec<ItemCrudo>> {
    items.try_iter().and_then(|iter| {
        iter.map(|item| extraer_item(&item?))
            .collect::<PyResult<Vec<_>>>()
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
    let py = identificador.py();
    let identificador: String = identificador.str()?.extract()?;
    let items =
        extraer_items(items).map_err(|error| Error::Validacion(error.to_string()).a_pyerr(py))?;
    py.detach(|| {
        registrar(
            ruta,
            &identificador,
            items,
            fecha_iso,
            hora,
            usuario,
            motivo,
        )
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn devolucion_registrar_con_codigo(
    ruta: &str,
    codigo: &str,
    identificador: &Bound<'_, PyAny>,
    items: &Bound<'_, PyAny>,
    fecha_iso: &str,
    hora: &str,
    usuario: &str,
    motivo: &str,
) -> PyResult<(String, Resultado)> {
    let py = identificador.py();
    let identificador: String = identificador.str()?.extract()?;
    let items =
        extraer_items(items).map_err(|error| Error::Validacion(error.to_string()).a_pyerr(py))?;
    py.detach(|| {
        registrar_con_codigo(
            ruta,
            codigo,
            &identificador,
            items,
            fecha_iso,
            hora,
            usuario,
            motivo,
        )
    })
    .map_err(|error| error.a_pyerr(py))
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
