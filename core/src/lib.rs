#![forbid(unsafe_code)]

use pyo3::prelude::*;

mod arqueo;
mod cantidades;
mod devoluciones;
mod dinero;
mod errores;
mod estadisticas;
mod identificador;
mod importador;
mod recuento;
mod secciones;
mod stock;
mod ventas;

#[pymodule]
fn bst_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("VERSION_API", 1)?;
    m.add_function(wrap_pyfunction!(
        identificador::identificador_normalizar_cuit,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(
        identificador::identificador_es_cuit_valido,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(identificador::identificador_tipo, m)?)?;
    m.add_function(wrap_pyfunction!(importador::importador_normalizar, m)?)?;
    m.add_function(wrap_pyfunction!(importador::importador_parsear_precio, m)?)?;
    m.add_function(wrap_pyfunction!(
        importador::importador_delimitadores_conteos,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(
        importador::importador_coincidir_columnas,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(
        secciones::importador_es_fila_de_encabezados,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(
        secciones::importador_es_fila_separadora,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(
        secciones::importador_detectar_secciones,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(cantidades::redondear, m)?)?;
    m.add_function(wrap_pyfunction!(cantidades::stock_conteos_en_milesimas, m)?)?;
    m.add_function(wrap_pyfunction!(recuento::stock_recuento_diferencia, m)?)?;
    m.add_function(wrap_pyfunction!(recuento::stock_recuento_preparar, m)?)?;
    m.add_function(wrap_pyfunction!(recuento::stock_recuento_aplicar, m)?)?;
    m.add_function(wrap_pyfunction!(arqueo::arqueo_calcular, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_subtotal, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_iva_incluido, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_totales, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_validar_pagos, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_efectivo, m)?)?;
    m.add_function(wrap_pyfunction!(estadisticas::estadisticas_calcular, m)?)?;
    m.add_function(wrap_pyfunction!(devoluciones::devolucion_registrar, m)?)?;
    m.add_function(wrap_pyfunction!(stock::stock_movimientos_aplicar, m)?)?;
    m.add_function(wrap_pyfunction!(stock::stock_movimiento_registrar, m)?)?;
    Ok(())
}
