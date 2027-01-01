use crate::dinero::redondear;
use crate::errores::{error_negocio, error_validacion};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyTuple};
use std::collections::HashMap;

const PREFIJO_COMODIN: &str = "COMODIN-";
const PREFIJO_MOVIMIENTO: &str = "Devolución venta";

type ItemProcesado = (String, f64, f64, f64);
type Resultado = (i64, i64, f64, Vec<ItemProcesado>);

fn texto_recortado(valor: &Bound<'_, PyAny>) -> PyResult<String> {
    valor.str()?.call_method0("strip")?.extract()
}

fn a_float(py: Python<'_>, valor: &Bound<'_, PyAny>) -> PyResult<f64> {
    py.import("builtins")?
        .getattr("float")?
        .call1((valor,))?
        .extract()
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

fn normalizar(
    py: Python<'_>,
    item: &Bound<'_, PyAny>,
    vendidos: &HashMap<String, f64>,
    precios: &HashMap<String, f64>,
    identificador: &str,
) -> PyResult<ItemProcesado> {
    let (codigo, cantidad, precio_opt) = if item.is_instance_of::<PyDict>() {
        let codigo = codigo_dict(item)?;
        let cantidad = a_float(py, &item.call_method1("get", ("cantidad", 0))?)?;
        let precio = item.call_method1("get", ("precio_unitario",))?;
        let precio = if precio.is_none() { None } else { Some(precio) };
        (codigo, cantidad, precio)
    } else if item.is_instance_of::<PyList>() || item.is_instance_of::<PyTuple>() {
        let codigo = texto_recortado(&item.get_item(0)?)?;
        let cantidad = a_float(py, &item.get_item(1)?)?;
        let precio = if item.len()? > 2 {
            Some(item.get_item(2)?)
        } else {
            None
        };
        (codigo, cantidad, precio)
    } else {
        let codigo = codigo_objeto(item)?;
        let cantidad = match item.getattr_opt("cantidad")? {
            Some(valor) => a_float(py, &valor)?,
            None => 0.0,
        };
        let precio = item
            .getattr_opt("precio_unitario")?
            .filter(|valor| !valor.is_none());
        (codigo, cantidad, precio)
    };

    if codigo.is_empty() {
        return Err(error_validacion(
            py,
            "El ítem a devolver no tiene código de producto.",
        ));
    }
    let precio = match precio_opt {
        Some(valor) => a_float(py, &valor)?,
        None => *precios.get(&codigo).unwrap_or(&0.0),
    };
    let subtotal = redondear(py, cantidad * precio, 2)?;
    if !cantidad.is_finite() || !precio.is_finite() || !subtotal.is_finite() {
        return Err(error_validacion(
            py,
            "La cantidad o el precio de la devolución no son válidos.",
        ));
    }
    if !vendidos.contains_key(&codigo) {
        return Err(error_validacion(
            py,
            &format!("El artículo '{codigo}' no pertenece a la venta {identificador}."),
        ));
    }
    if cantidad <= 0.0 {
        return Err(error_validacion(
            py,
            "La cantidad a devolver debe ser mayor a 0.",
        ));
    }
    Ok((codigo, cantidad, precio, subtotal))
}

#[pyfunction]
pub fn devolucion_registrar(
    conexion: &Bound<'_, PyAny>,
    identificador: &Bound<'_, PyAny>,
    items: &Bound<'_, PyAny>,
    fecha_iso: &str,
    hora: &str,
    usuario: &str,
    motivo: &str,
) -> PyResult<Resultado> {
    let py = conexion.py();
    if !conexion.getattr("in_transaction")?.is_truthy()? {
        return Err(error_negocio(
            py,
            "Se requiere una transacción de escritura activa.",
        ));
    }
    let identificador_texto: String = identificador.str()?.extract()?;
    let repo = py.import("repositories.venta_repositorio")?;
    let venta_fila = repo
        .getattr("fila_venta")?
        .call1((conexion, identificador))?;
    if venta_fila.is_none() {
        return Err(error_validacion(
            py,
            &format!("No se encontró la venta {identificador_texto}."),
        ));
    }
    let estado: String = venta_fila
        .get_item("estado")?
        .str()?
        .call_method0("strip")?
        .call_method0("lower")?
        .extract()?;
    if estado == "anulada" {
        return Err(error_validacion(
            py,
            "No se puede devolver una venta anulada.",
        ));
    }
    repo.getattr("validar_modificacion")?
        .call1((&venta_fila,))?;
    let id_numerico_venta: i64 = venta_fila.get_item("id")?.extract()?;
    let renglones = py
        .import("models.venta_registrada")?
        .getattr("leer_detalle")?
        .call1((venta_fila.get_item("detalle")?,))?;
    let mut vendidos: HashMap<String, f64> = HashMap::new();
    let mut precios: HashMap<String, f64> = HashMap::new();
    for renglon in renglones.try_iter()? {
        let renglon = renglon?;
        let codigo: String = renglon.getattr("codigo")?.extract()?;
        let cantidad: f64 = renglon.getattr("cantidad")?.extract()?;
        let acumulado = *vendidos.get(&codigo).unwrap_or(&0.0) + cantidad;
        vendidos.insert(codigo.clone(), acumulado);
        if let std::collections::hash_map::Entry::Vacant(entrada) = precios.entry(codigo) {
            let precio = if cantidad != 0.0 {
                let subtotal: f64 = renglon.getattr("subtotal")?.extract()?;
                redondear(py, subtotal / cantidad, 2)?
            } else {
                renglon.getattr("precio_unitario")?.extract()?
            };
            entrada.insert(precio);
        }
    }

    let filas = conexion
        .call_method1(
            "execute",
            (
                "SELECT di.codigo_producto, SUM(di.cantidad) as total_devuelto \
                 FROM devolucion_items di \
                 JOIN devoluciones d ON d.id = di.devolucion_id \
                 WHERE d.venta_id = ? AND d.anulada = 0 \
                 GROUP BY di.codigo_producto",
                (id_numerico_venta,),
            ),
        )?
        .call_method0("fetchall")?;
    let mut devueltos: HashMap<String, f64> = HashMap::new();
    for fila in filas.try_iter()? {
        let fila = fila?;
        let codigo: String = fila.get_item("codigo_producto")?.str()?.extract()?;
        let total: f64 = a_float(py, &fila.get_item("total_devuelto")?)?;
        devueltos.insert(codigo, total);
    }

    let mut procesados: Vec<ItemProcesado> = Vec::new();
    for item in items.try_iter()? {
        let item = item?;
        let (codigo, cantidad, precio, subtotal) =
            normalizar(py, &item, &vendidos, &precios, &identificador_texto)?;
        let disponible = redondear(
            py,
            *vendidos.get(&codigo).unwrap_or(&0.0) - *devueltos.get(&codigo).unwrap_or(&0.0),
            4,
        )?;
        if cantidad > disponible {
            return Err(error_validacion(
                py,
                &format!(
                    "No se puede devolver más cantidad de la vendida para el producto '{codigo}'."
                ),
            ));
        }
        *devueltos.entry(codigo.clone()).or_insert(0.0) += cantidad;
        procesados.push((codigo, cantidad, precio, subtotal));
    }

    let mut suma = 0.0;
    for (_, _, _, subtotal) in &procesados {
        suma += *subtotal;
    }
    let total_devolucion = redondear(py, suma, 2)?;

    let cursor = conexion.call_method1(
        "execute",
        (
            "INSERT INTO devoluciones(venta_id, fecha, hora, usuario, total, anulada, motivo) \
             VALUES (?, ?, ?, ?, ?, 0, ?)",
            (
                id_numerico_venta,
                fecha_iso,
                hora,
                usuario,
                total_devolucion,
                motivo,
            ),
        ),
    )?;
    if cursor.getattr("rowcount")?.extract::<i64>()? != 1 {
        return Err(error_negocio(py, "No se registró la devolución."));
    }
    let devolucion_id: i64 = cursor.getattr("lastrowid")?.extract()?;

    let texto_movimiento = format!("{PREFIJO_MOVIMIENTO} {identificador_texto}: {motivo}");
    for (codigo, cantidad, precio, subtotal) in &procesados {
        let cursor = conexion.call_method1(
            "execute",
            (
                "INSERT INTO devolucion_items(devolucion_id, codigo_producto, cantidad, \
                 precio_unitario, subtotal) VALUES (?, ?, ?, ?, ?)",
                (devolucion_id, codigo, cantidad, precio, subtotal),
            ),
        )?;
        if cursor.getattr("rowcount")?.extract::<i64>()? != 1 {
            return Err(error_negocio(
                py,
                "No se registró el detalle de la devolución.",
            ));
        }
        if codigo.starts_with(PREFIJO_COMODIN) {
            continue;
        }
        let cursor = conexion.call_method1(
            "execute",
            (
                "UPDATE productos SET stock_actual = stock_actual + ? WHERE codigo = ?",
                (cantidad, codigo),
            ),
        )?;
        if cursor.getattr("rowcount")?.extract::<i64>()? != 1 {
            return Err(error_negocio(
                py,
                &format!("No se restituyó el stock de {codigo}."),
            ));
        }
        let cursor = conexion.call_method1(
            "execute",
            (
                "INSERT INTO movimientos(fecha, codigo_producto, tipo, cantidad, motivo) \
                 VALUES (?, ?, 'Entrada', ?, ?)",
                (fecha_iso, codigo, cantidad, &texto_movimiento),
            ),
        )?;
        if cursor.getattr("rowcount")?.extract::<i64>()? != 1 {
            return Err(error_negocio(
                py,
                "No se registró el movimiento de la devolución.",
            ));
        }
    }
    Ok((
        devolucion_id,
        id_numerico_venta,
        total_devolucion,
        procesados,
    ))
}
