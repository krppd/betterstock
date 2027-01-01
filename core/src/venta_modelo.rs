use crate::dinero::{centavos, desde_centavos};
use crate::errores::Error;
use crate::venta_dominio::{self, Pago, Renglon};
use crate::ventas;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};

#[pyfunction]
pub fn venta_detalle_parsear(py: Python<'_>, texto: &str) -> PyResult<Py<PyList>> {
    let renglones =
        venta_dominio::leer_detalle(texto).map_err(|mensaje| Error::Valor(mensaje).a_pyerr(py))?;
    let lista = PyList::empty(py);
    for renglon in renglones {
        lista.append((
            renglon.codigo,
            renglon.nombre,
            renglon.cantidad,
            renglon.precio_unitario,
            renglon.alicuota_iva,
            renglon.descuento,
        ))?;
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn venta_detalle_serializar(
    py: Python<'_>,
    renglones: Vec<(String, String, f64, f64, f64, f64)>,
) -> PyResult<String> {
    let datos: Vec<Renglon> = renglones
        .into_iter()
        .map(|(codigo, nombre, cantidad, precio, alicuota, descuento)| {
            Renglon::nuevo(codigo, nombre, cantidad, precio, alicuota, descuento)
        })
        .collect();
    venta_dominio::serializar_detalle(&datos).map_err(|error| match error {
        Error::Validacion(mensaje) => Error::Valor(mensaje).a_pyerr(py),
        otro => otro.a_pyerr(py),
    })
}

#[pyfunction]
pub fn venta_pagos_parsear(py: Python<'_>, texto: &str) -> PyResult<Py<PyList>> {
    let pagos =
        venta_dominio::leer_pagos(texto).map_err(|mensaje| Error::Valor(mensaje).a_pyerr(py))?;
    let lista = PyList::empty(py);
    for pago in pagos {
        lista.append((pago.medio, pago.importe, pago.datos, pago.recibido))?;
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn venta_pagos_serializar(
    py: Python<'_>,
    pagos: Vec<(String, f64, String, f64)>,
) -> PyResult<String> {
    let mut datos = Vec::with_capacity(pagos.len());
    for (medio, importe, texto, recibido) in pagos {
        let pago = Pago::nuevo(medio, importe, texto, recibido).map_err(|error| match error {
            Error::Validacion(mensaje) => Error::Valor(mensaje).a_pyerr(py),
            otro => otro.a_pyerr(py),
        })?;
        datos.push(pago);
    }
    venta_dominio::serializar_pagos(&datos).map_err(|error| match error {
        Error::Validacion(mensaje) => Error::Valor(mensaje).a_pyerr(py),
        otro => otro.a_pyerr(py),
    })
}

#[pyfunction]
pub fn venta_pago_normalizar(
    py: Python<'_>,
    medio: &str,
    importe: f64,
    datos: &str,
    recibido: f64,
) -> PyResult<(String, f64, String, f64)> {
    let pago =
        Pago::nuevo(medio.to_string(), importe, datos.to_string(), recibido).map_err(|error| {
            match error {
                Error::Validacion(mensaje) => Error::Valor(mensaje).a_pyerr(py),
                otro => otro.a_pyerr(py),
            }
        })?;
    Ok((pago.medio, pago.importe, pago.datos, pago.recibido))
}

#[pyfunction]
pub fn venta_pago_vuelto(recibido: f64, importe: f64) -> f64 {
    desde_centavos(centavos(recibido) - centavos(importe))
}

#[pyfunction]
pub fn venta_registrada_resumen(
    py: Python<'_>,
    renglones: Vec<(String, String, f64, f64, f64, f64)>,
    descuento_global: f64,
    recargo: f64,
    total: f64,
) -> PyResult<Py<PyDict>> {
    let parseados: Vec<Renglon> = renglones
        .into_iter()
        .map(|(codigo, nombre, cantidad, precio, alicuota, descuento)| {
            Renglon::nuevo(codigo, nombre, cantidad, precio, alicuota, descuento)
        })
        .collect();
    let lineas: Vec<(f64, f64, f64)> = parseados
        .iter()
        .map(|r| (r.precio_unitario, r.cantidad, r.descuento))
        .collect();
    let (subtotal, descuento, adicional, _) = ventas::totales(lineas, descuento_global, recargo);
    let unidades =
        crate::cantidades::redondear_valor(parseados.iter().map(|r| r.cantidad).sum::<f64>());
    let mut iva_detalle = 0.0;
    for renglon in &parseados {
        let subtotal_linea =
            ventas::venta_subtotal(renglon.precio_unitario, renglon.cantidad, renglon.descuento);
        let iva = ventas::venta_iva_incluido(subtotal_linea, renglon.alicuota_iva)
            .map_err(|error| error.a_pyerr(py))?;
        iva_detalle += iva;
    }
    let base = subtotal - iva_detalle;
    let alicuota_promedio = if base <= 0.0 {
        0.0
    } else {
        iva_detalle / base * 100.0
    };
    let factor_total = if subtotal <= 0.0 {
        1.0
    } else {
        total / subtotal
    };
    let iva_total = iva_detalle * factor_total;
    let salida = PyDict::new(py);
    salida.set_item("unidades", unidades)?;
    salida.set_item("subtotal_detalle", subtotal)?;
    salida.set_item("iva_detalle", iva_detalle)?;
    salida.set_item("alicuota_promedio", alicuota_promedio)?;
    salida.set_item("factor_total", factor_total)?;
    salida.set_item("iva_total", iva_total)?;
    salida.set_item("monto_descuento_global", descuento)?;
    salida.set_item("monto_recargo", adicional)?;
    Ok(salida.unbind())
}

#[pyfunction]
pub fn venta_pagos_resumen(pagos: Vec<(String, f64, String, f64)>) -> (String, String, f64, f64) {
    let medios: Vec<String> = pagos.iter().map(|p| p.0.clone()).collect();
    let unicos: std::collections::BTreeSet<&String> = medios.iter().collect();
    let medio = if unicos.len() == 1 {
        medios[0].clone()
    } else {
        "mixto".to_string()
    };
    let datos = pagos
        .iter()
        .filter(|p| !p.2.is_empty())
        .map(|p| p.2.clone())
        .collect::<Vec<_>>()
        .join(" + ");
    let efectivo = pagos
        .iter()
        .filter(|p| p.0 == "efectivo")
        .map(|p| (p.3, p.1))
        .collect::<Vec<_>>();
    let (recibido, vuelto) = ventas::efectivo(efectivo);
    (medio, datos, recibido, vuelto)
}

#[pyfunction]
pub fn venta_requiere_cuenta(medio: &str, medios: Vec<String>) -> bool {
    venta_dominio::es_fiado(medio) || medios.iter().any(|m| venta_dominio::es_fiado(m))
}

#[pyfunction]
pub fn venta_pago_unico(
    py: Python<'_>,
    medio: &str,
    total: f64,
    datos: &str,
    monto_recibido: f64,
) -> PyResult<(String, f64, String, f64)> {
    let recibido = if monto_recibido == 0.0 {
        total
    } else {
        monto_recibido
    };
    let pago =
        Pago::nuevo(medio.to_string(), total, datos.to_string(), recibido).map_err(|error| {
            match error {
                Error::Validacion(mensaje) => Error::Valor(mensaje).a_pyerr(py),
                otro => otro.a_pyerr(py),
            }
        })?;
    Ok((pago.medio, pago.importe, pago.datos, pago.recibido))
}
