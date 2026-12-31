use pyo3::exceptions::{PyArithmeticError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyString;

const MAXIMO: u32 = 999_999_999;
const TOPE: &str = "El stock actual no puede superar 999.999,999 unidades.";

pub fn milesimas(texto: &str) -> Option<u32> {
    let mut valor = 0;
    let mut decimales = None;
    let mut hay_digitos = false;
    for byte in texto.strip_prefix('+').unwrap_or(texto).bytes() {
        match byte {
            b'.' | b',' if decimales.is_none() => decimales = Some(0),
            b'0'..=b'9' => {
                hay_digitos = true;
                let digito = u32::from(byte - b'0');
                match decimales {
                    None if valor > 99_999 => return None,
                    None => valor = valor * 10 + digito,
                    Some(n @ 0..=2) => {
                        valor = valor * 10 + digito;
                        decimales = Some(n + 1);
                    }
                    Some(3) => {
                        valor += u32::from(digito >= 5);
                        decimales = Some(4);
                    }
                    _ => {}
                }
            }
            _ => return None,
        }
    }
    for _ in decimales.unwrap_or(0)..3 {
        valor *= 10;
    }
    (hay_digitos && valor <= MAXIMO).then_some(valor)
}

#[pyfunction]
pub fn stock_conteos_en_milesimas(textos: Vec<String>) -> Vec<Option<u32>> {
    textos.iter().map(|s| milesimas(s)).collect()
}

fn cuantizar(decimal: &Bound<'_, PyAny>, valor: &Bound<'_, PyAny>) -> PyResult<f64> {
    valor
        .call_method1("quantize", (decimal.call1(("0.001",))?, "ROUND_HALF_UP"))?
        .extract()
}

pub fn conteo(py: Python<'_>, codigo: &str, texto: &str) -> PyResult<f64> {
    let texto = texto.trim();
    if let Some(n) = milesimas(texto) {
        return Ok(f64::from(n) / 1000.0);
    }
    let invalido = || {
        PyValueError::new_err(format!(
            "El conteo del producto {codigo} no es un número válido."
        ))
    };
    let decimal = py.import("decimal")?.getattr("Decimal")?;
    let numero = match decimal.call1((texto.replace(',', "."),)) {
        Ok(n) => n,
        Err(e) if e.is_instance_of::<PyArithmeticError>(py) => return Err(invalido()),
        Err(e) => return Err(e),
    };
    if !numero.call_method0("is_finite")?.is_truthy()? {
        return Err(invalido());
    }
    if numero.lt(0)? {
        return Err(PyValueError::new_err(format!(
            "El conteo del producto {codigo} no puede ser negativo."
        )));
    }
    if numero.ge(decimal.call1(("999999.9995",))?)? {
        return Err(PyValueError::new_err(TOPE));
    }
    cuantizar(&decimal, &numero)
}

#[pyfunction(name = "cantidad_redondear")]
pub fn redondear(py: Python<'_>, n: f64) -> PyResult<f64> {
    if !n.is_finite() || n.abs() >= 1e25 {
        return Ok(0.0);
    }
    let escalado = n * 1000.0;
    if n.abs() < 1e9 && (escalado.fract().abs() - 0.5).abs() > 0.001 {
        return Ok(escalado.round() / 1000.0);
    }
    let decimal = py.import("decimal")?.getattr("Decimal")?;
    let texto = n.into_pyobject(py)?.str()?;
    cuantizar(&decimal, &decimal.call1((texto,))?)
}

pub fn stock_fila(valor: &Bound<'_, PyAny>) -> PyResult<f64> {
    let py = valor.py();
    let numero = if valor.is_instance_of::<PyString>() {
        match py.import("builtins")?.getattr("float")?.call1((valor,)) {
            Ok(n) => n.extract::<f64>()?,
            Err(e) if e.is_instance_of::<PyValueError>(py) => 0.0,
            Err(e) => return Err(e),
        }
    } else if valor.is_none() || valor.is_instance_of::<pyo3::types::PyBytes>() {
        0.0
    } else {
        valor.extract::<f64>()?
    };
    redondear(py, numero.max(0.0))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn redondeo_decimal_y_limites() {
        for (texto, n) in [
            ("+.5", 500),
            ("1.", 1000),
            ("00000", 0),
            (",0005", 1),
            ("12.9995", 13000),
            ("999999.99949999999999999", MAXIMO),
        ] {
            assert_eq!(milesimas(texto), Some(n), "{texto}");
        }
        for texto in [
            "",
            ".",
            "++0",
            "-",
            "0,1.2",
            "-0.0001",
            "2e-3",
            "0.23451!",
            "999999.9995",
            "1000000",
            "9999999999999999999999",
        ] {
            assert_eq!(milesimas(texto), None, "{texto}");
        }
    }
}
