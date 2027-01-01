use crate::dinero::{Suma, centavos, desde_centavos, redondear};
use crate::errores::Error;
use pyo3::prelude::*;

pub fn venta_subtotal(precio: f64, cantidad: f64, descuento: f64) -> f64 {
    precio * cantidad * (1.0 - descuento / 100.0)
}

pub fn venta_iva_incluido(subtotal: f64, alicuota: f64) -> Result<f64, Error> {
    if alicuota == 0.0 {
        return Ok(0.0);
    }
    let divisor = 1.0 + alicuota / 100.0;
    if divisor == 0.0 {
        return Err(Error::ZeroDivision("float division by zero".to_string()));
    }
    Ok(subtotal - subtotal / divisor)
}

pub fn importes(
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

pub fn totales(
    renglones: Vec<(f64, f64, f64)>,
    descuento_global: f64,
    recargo: f64,
) -> (f64, f64, f64, f64) {
    let (subtotal, descuento, adicional) = importes(renglones, descuento_global, recargo);
    let total = redondear(subtotal - descuento + adicional, 2);
    (subtotal, descuento, adicional, total)
}

pub fn validar_pagos(pagos: Vec<f64>, total: f64) -> (f64, bool) {
    let suma = redondear(pagos.into_iter().sum::<Suma>().total(), 2);
    (suma, redondear((suma - total).abs(), 2) <= 0.01)
}

pub fn efectivo(pagos: Vec<(f64, f64)>) -> (f64, f64) {
    let mut recibido = Suma::default();
    let mut vuelto = Suma::default();
    for (entregado, aplicado) in pagos {
        recibido.agregar(entregado);
        if entregado != aplicado {
            let diferencia = centavos(entregado) - centavos(aplicado);
            let importe = desde_centavos(diferencia);
            vuelto.agregar(redondear(importe, 2));
        }
    }
    (redondear(recibido.total(), 2), redondear(vuelto.total(), 2))
}

#[pyfunction(name = "venta_subtotal")]
pub fn venta_subtotal_py(precio: f64, cantidad: f64, descuento: f64) -> f64 {
    venta_subtotal(precio, cantidad, descuento)
}

#[pyfunction(name = "venta_iva_incluido")]
pub fn venta_iva_incluido_py(py: Python<'_>, subtotal: f64, alicuota: f64) -> PyResult<f64> {
    venta_iva_incluido(subtotal, alicuota).map_err(|error| error.a_pyerr(py))
}

#[pyfunction(name = "venta_totales")]
pub fn venta_totales_py(
    renglones: Vec<(f64, f64, f64)>,
    descuento_global: f64,
    recargo: f64,
) -> (f64, f64, f64, f64) {
    totales(renglones, descuento_global, recargo)
}

#[pyfunction(name = "venta_validar_pagos")]
pub fn venta_validar_pagos_py(pagos: Vec<f64>, total: f64) -> (f64, bool) {
    validar_pagos(pagos, total)
}

#[pyfunction(name = "venta_efectivo")]
pub fn venta_efectivo_py(pagos: Vec<(f64, f64)>) -> (f64, f64) {
    efectivo(pagos)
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

    #[test]
    fn redondea_totales_y_pagos() {
        assert_eq!(
            totales(vec![(200.0, 0.375, 12.75), (0.01, 0.5, 0.0)], 13.0, 8.5).3,
            61.77
        );
        assert_eq!(
            validar_pagos(vec![0.01, 189.61, 10.38], 199.99),
            (200.0, true)
        );
        assert_eq!(
            validar_pagos(vec![0.01, 189.61, 10.38], 200.02),
            (200.0, false)
        );
        assert_eq!(efectivo(vec![(1.0, 0.01), (200.0, 189.61)]), (201.0, 11.38));
    }
}

fn cantidad_texto(texto: &str) -> Option<f64> {
    let limpio = texto.trim().replace(',', ".");
    if !crate::cantidades::es_cantidad_texto(texto) {
        return None;
    }
    let valor = crate::decimal::parse_f64(&limpio, false)?;
    if !valor.is_finite() {
        return None;
    }
    Some(valor)
}

pub fn candidatos(texto: &str) -> Vec<(String, f64)> {
    let partes: Vec<&str> = texto.split('*').collect();
    if partes.len() != 2 {
        return vec![(texto.to_string(), 1.0)];
    }
    let izquierda = partes[0];
    let derecha = partes[1];
    let cantidad_izquierda = cantidad_texto(izquierda);
    let cantidad_derecha = cantidad_texto(derecha);
    match (cantidad_izquierda, cantidad_derecha) {
        (None, None) => vec![(texto.to_string(), 1.0)],
        (Some(cantidad), None) => {
            if derecha.is_empty() {
                vec![(texto.to_string(), 1.0)]
            } else {
                vec![(derecha.to_string(), cantidad)]
            }
        }
        (None, Some(cantidad)) => {
            if izquierda.is_empty() {
                vec![(texto.to_string(), 1.0)]
            } else {
                vec![(izquierda.to_string(), cantidad)]
            }
        }
        (Some(izquierda_cantidad), Some(derecha_cantidad)) => {
            if izquierda_cantidad <= derecha_cantidad {
                vec![
                    (derecha.to_string(), izquierda_cantidad),
                    (izquierda.to_string(), derecha_cantidad),
                ]
            } else {
                vec![
                    (izquierda.to_string(), derecha_cantidad),
                    (derecha.to_string(), izquierda_cantidad),
                ]
            }
        }
    }
}

#[pyfunction]
pub fn venta_candidatos_cantidad(
    py: Python<'_>,
    texto: &str,
) -> PyResult<pyo3::Py<pyo3::types::PyList>> {
    let lista = pyo3::types::PyList::empty(py);
    for candidato in candidatos(texto) {
        lista.append(candidato)?;
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn venta_validar_item(
    py: Python<'_>,
    precio: f64,
    alicuota: f64,
    descuento: f64,
) -> PyResult<()> {
    if precio < 0.0 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "El precio no puede ser negativo.",
        ));
    }
    if alicuota < 0.0 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "La alícuota no puede ser negativa.",
        ));
    }
    if !(0.0..=100.0).contains(&descuento) {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "El descuento debe estar entre 0 y 100.",
        ));
    }
    let _ = py;
    Ok(())
}

#[pyfunction]
pub fn venta_validar_descuento(py: Python<'_>, descuento: f64) -> PyResult<()> {
    if !(0.0..=100.0).contains(&descuento) {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "El descuento debe estar entre 0 y 100.",
        ));
    }
    let _ = py;
    Ok(())
}

#[pyfunction]
pub fn venta_validar_porcentaje(py: Python<'_>, valor: f64, descripcion: &str) -> PyResult<f64> {
    if !(0.0..=100.0).contains(&valor) {
        return Err(pyo3::exceptions::PyValueError::new_err(format!(
            "{descripcion} debe estar entre 0 y 100."
        )));
    }
    let _ = py;
    Ok(valor)
}

#[pyfunction]
pub fn venta_cantidad_item(py: Python<'_>, valor: f64) -> PyResult<f64> {
    let valor = crate::cantidades::redondear_valor(valor);
    if valor <= 0.0 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "La cantidad debe ser mayor a 0.",
        ));
    }
    let _ = py;
    Ok(valor)
}

#[pyfunction]
pub fn venta_cantidad_acumulada(py: Python<'_>, actual: f64, agregado: f64) -> PyResult<f64> {
    venta_cantidad_item(py, actual + agregado)
}

#[pyfunction]
pub fn venta_cantidad_restante(actual: f64, toda_linea: bool) -> Option<f64> {
    let restante = actual - 1.0;
    if toda_linea || restante <= 0.0 {
        None
    } else {
        Some(restante)
    }
}

#[pyfunction]
pub fn venta_tiene_separadores(texto: &str) -> bool {
    texto.contains(';') || texto.contains('|')
}

#[pyfunction]
pub fn venta_validar_descripcion_comodin(py: Python<'_>, descripcion: &str) -> PyResult<String> {
    let nombre = descripcion.trim();
    if nombre.is_empty() {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "La descripción del comodín no puede estar vacía.",
        ));
    }
    for separador in [';', '|'] {
        if nombre.contains(separador) {
            return Err(pyo3::exceptions::PyValueError::new_err(format!(
                "La descripción del comodín no puede llevar '{separador}'."
            )));
        }
    }
    let _ = py;
    Ok(nombre.to_string())
}

#[pyfunction]
pub fn venta_validar_texto_sin_separadores(
    py: Python<'_>,
    texto: &str,
    descripcion: &str,
) -> PyResult<String> {
    for separador in [';', '|'] {
        if texto.contains(separador) {
            return Err(pyo3::exceptions::PyValueError::new_err(format!(
                "{descripcion} no puede llevar '{separador}'."
            )));
        }
    }
    let _ = py;
    Ok(texto.to_string())
}

#[pyfunction]
pub fn venta_validar_agregado(
    py: Python<'_>,
    stock_actual: f64,
    nombre: &str,
    en_venta: f64,
    cantidad: f64,
) -> PyResult<f64> {
    if stock_actual <= 0.0 {
        return Err(crate::errores::Error::SinStock(nombre.to_string()).a_pyerr(py));
    }
    let cantidad = crate::cantidades::redondear_valor(cantidad);
    if cantidad <= 0.0 {
        return Err(crate::errores::Error::Validacion(
            "La cantidad debe ser mayor a 0.".to_string(),
        )
        .a_pyerr(py));
    }
    let en_venta = crate::cantidades::redondear_valor(en_venta);
    let total = crate::cantidades::redondear_valor(en_venta + cantidad);
    let stock = crate::cantidades::redondear_valor(stock_actual);
    if total > stock {
        return Err(crate::errores::Error::LimiteStock.a_pyerr(py));
    }
    Ok(cantidad)
}

#[pyfunction]
pub fn venta_es_fiado(medio: &str) -> bool {
    crate::venta_dominio::es_fiado(medio)
}

#[pyfunction]
pub fn venta_es_efectivo(medio: &str) -> bool {
    medio == "efectivo"
}
