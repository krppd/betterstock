use crate::cantidades;
use crate::dinero::{centavos_validos, redondear};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;

type CajaMovimientoNormalizado = (String, String, String, f64, String, String, String, String);

pub fn validar_movimiento_caja(tipo: &str, concepto: &str, importe: f64) -> Result<f64, String> {
    if tipo != "egreso" && tipo != "ingreso" {
        return Err(format!("Tipo de movimiento inválido: '{tipo}'"));
    }
    if concepto.trim().is_empty() {
        return Err("El concepto es obligatorio.".to_string());
    }
    let importe = redondear(importe, 2);
    if centavos_validos(importe).is_none() {
        return Err("El importe no es válido.".to_string());
    }
    if importe <= 0.0 {
        return Err("El importe debe ser mayor a cero.".to_string());
    }
    Ok(importe)
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn caja_movimiento_normalizar(
    hora: &str,
    tipo: &str,
    concepto: &str,
    importe: f64,
    categoria: &str,
    usuario: &str,
    anulado_por: &str,
    motivo: &str,
) -> PyResult<CajaMovimientoNormalizado> {
    let importe =
        validar_movimiento_caja(tipo, concepto, importe).map_err(PyValueError::new_err)?;
    Ok((
        hora.trim().to_string(),
        tipo.to_string(),
        concepto.trim().to_string(),
        importe,
        categoria.trim().to_string(),
        usuario.trim().to_string(),
        anulado_por.trim().to_string(),
        motivo.trim().to_string(),
    ))
}

#[pyfunction]
pub fn movimiento_cantidad(cantidad: f64) -> PyResult<f64> {
    let valor = cantidades::redondear_valor(cantidad);
    if valor < 0.0 {
        return Err(PyValueError::new_err("La cantidad no puede ser negativa."));
    }
    Ok(valor)
}

#[allow(clippy::too_many_arguments)]
#[pyfunction]
pub fn turno_normalizar(
    py: Python<'_>,
    hora_apertura: &str,
    usuario_apertura: &str,
    fondo_inicial: f64,
    hora_cierre: &str,
    usuario_cierre: &str,
    cantidad_ventas: i64,
    total_esperado: f64,
    efectivo_esperado: f64,
    declarado: f64,
    diferencia: f64,
    sobrante: f64,
    faltante: f64,
    medios: &str,
    notas: &str,
    estado: &str,
) -> PyResult<Py<PyDict>> {
    let salida = PyDict::new(py);
    salida.set_item("hora_apertura", hora_apertura)?;
    salida.set_item("usuario_apertura", usuario_apertura.trim())?;
    salida.set_item("fondo_inicial", redondear(fondo_inicial, 2))?;
    salida.set_item("hora_cierre", hora_cierre)?;
    salida.set_item("usuario_cierre", usuario_cierre.trim())?;
    salida.set_item("cantidad_ventas", cantidad_ventas)?;
    salida.set_item("total_esperado", redondear(total_esperado, 2))?;
    salida.set_item("efectivo_esperado", redondear(efectivo_esperado, 2))?;
    salida.set_item("declarado", redondear(declarado, 2))?;
    salida.set_item("diferencia", redondear(diferencia, 2))?;
    salida.set_item("sobrante", redondear(sobrante, 2))?;
    salida.set_item("faltante", redondear(faltante, 2))?;
    salida.set_item("medios", medios)?;
    salida.set_item("notas", notas.trim())?;
    salida.set_item("estado", estado)?;
    Ok(salida.unbind())
}

#[pyfunction]
pub fn turno_cierre_normalizar(
    declarado: f64,
    diferencia: f64,
    usuario: &str,
    notas: &str,
) -> (f64, f64, f64, f64, String, String) {
    let declarado = redondear(declarado, 2);
    let diferencia = redondear(diferencia, 2);
    (
        declarado,
        diferencia,
        diferencia.max(0.0),
        (-diferencia).max(0.0),
        usuario.trim().to_string(),
        notas.trim().to_string(),
    )
}

#[pyfunction]
pub fn dinero_redondear(valor: f64) -> f64 {
    redondear(valor, 2)
}

#[pyfunction]
pub fn cierre_cuadra(diferencia: f64) -> bool {
    diferencia.abs() < 0.01
}

#[pyfunction]
pub fn movimiento_aplicar(tipo: &str, stock_actual: f64, cantidad: f64) -> PyResult<f64> {
    match tipo {
        "Entrada" => Ok(cantidades::redondear_valor(stock_actual + cantidad)),
        "Salida" => Ok(cantidades::redondear_valor(stock_actual - cantidad).max(0.0)),
        "Ajuste" => Ok(cantidad),
        _ => Err(PyValueError::new_err(format!(
            "Tipo de movimiento desconocido: '{tipo}'"
        ))),
    }
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn turno_intervalo(
    fecha_apertura: &str,
    hora_apertura: &str,
    fecha_cierre: Option<&str>,
    hora_cierre: &str,
    cerrado: bool,
    ahora_fecha: &str,
    ahora_hora: &str,
) -> (String, String, String, String, bool) {
    if cerrado && let Some(cierre) = fecha_cierre {
        return (
            fecha_apertura.to_string(),
            hora_apertura.to_string(),
            cierre.to_string(),
            hora_cierre.to_string(),
            false,
        );
    }
    let (fin_fecha, fin_hora) = if ahora_fecha <= fecha_apertura {
        (fecha_apertura.to_string(), "23:59:59".to_string())
    } else {
        (ahora_fecha.to_string(), ahora_hora.to_string())
    };
    (
        fecha_apertura.to_string(),
        hora_apertura.to_string(),
        fin_fecha,
        fin_hora,
        true,
    )
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn turno_intervalo_contiene(
    inicio_fecha: &str,
    inicio_hora: &str,
    fin_fecha: &str,
    fin_hora: &str,
    incluir_fin: bool,
    fecha: &str,
    hora: &str,
) -> bool {
    if hora.is_empty() {
        return false;
    }
    let punto = (fecha, hora);
    let inicio = (inicio_fecha, inicio_hora);
    let fin = (fin_fecha, fin_hora);
    punto >= inicio
        && if incluir_fin {
            punto <= fin
        } else {
            punto < fin
        }
}
