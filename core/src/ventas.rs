use crate::dinero::{Suma, centavos, redondear};
use pyo3::exceptions::PyZeroDivisionError;
use pyo3::prelude::*;

#[pyfunction]
pub fn venta_subtotal(precio: f64, cantidad: f64, descuento: f64) -> f64 {
    precio * cantidad * (1.0 - descuento / 100.0)
}

#[pyfunction]
pub fn venta_iva_incluido(subtotal: f64, alicuota: f64) -> PyResult<f64> {
    if alicuota == 0.0 {
        return Ok(0.0);
    }
    let divisor = 1.0 + alicuota / 100.0;
    if divisor == 0.0 {
        return Err(PyZeroDivisionError::new_err("float division by zero"));
    }
    Ok(subtotal - subtotal / divisor)
}

fn importes(
    renglones: Vec<(f64, f64, f64)>,
    descuento_global: f64,
    recargo: f64,
) -> (f64, f64, f64) {
    let subtotal = renglones
        .into_iter()
        .map(|(precio, cantidad, dto)| venta_subtotal(precio, cantidad, dto))
        .sum::<Suma>()
        .total();
    let descuento = subtotal * descuento_global / 100.0;
    let adicional = (subtotal - descuento) * recargo / 100.0;
    (subtotal, descuento, adicional)
}

#[pyfunction]
pub fn venta_totales(
    py: Python<'_>,
    renglones: Vec<(f64, f64, f64)>,
    descuento_global: f64,
    recargo: f64,
) -> PyResult<(f64, f64, f64, f64)> {
    let (subtotal, descuento, adicional) = importes(renglones, descuento_global, recargo);
    let total = redondear(py, subtotal - descuento + adicional, 2)?;
    Ok((subtotal, descuento, adicional, total))
}

#[pyfunction]
pub fn venta_validar_pagos(py: Python<'_>, pagos: Vec<f64>, total: f64) -> PyResult<(f64, bool)> {
    let suma = redondear(py, pagos.into_iter().sum::<Suma>().total(), 2)?;
    Ok((suma, redondear(py, (suma - total).abs(), 2)? <= 0.01))
}

#[pyfunction]
pub fn venta_efectivo(py: Python<'_>, pagos: Vec<(f64, f64)>) -> PyResult<(f64, f64)> {
    let mut recibido = Suma::default();
    let mut vuelto = Suma::default();
    for (entregado, aplicado) in pagos {
        recibido.agregar(entregado);
        if entregado != aplicado {
            let diferencia = centavos(py, entregado)? - centavos(py, aplicado)?;
            let importe = diferencia
                .into_pyobject(py)?
                .call_method1("__truediv__", (100,))?;
            vuelto.agregar(redondear(py, importe.extract()?, 2)?);
        }
    }
    Ok((
        redondear(py, recibido.total(), 2)?,
        redondear(py, vuelto.total(), 2)?,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn recargo_se_aplica_despues_de_ambos_descuentos() {
        let lineas = vec![(20.0, 2.5, 10.0), (10.0, 0.5, 0.0)];
        assert_eq!(importes(lineas, 20.0, 10.0), (50.0, 10.0, 4.0));
        assert_eq!(importes(vec![], 0.0, 100.0), (0.0, 0.0, 0.0));
    }

    #[test]
    fn conserva_fracciones_y_precio_con_iva() {
        assert_eq!(venta_subtotal(0.01, 0.5, 0.0), 0.005);
        assert_eq!(venta_iva_incluido(121.0, 21.0).unwrap(), 21.0);
        assert_eq!(venta_iva_incluido(123.45, 0.0).unwrap(), 0.0);
    }
}
