use crate::decimal::{self, Parseado};
use crate::errores::Error;
use pyo3::exceptions::PyValueError;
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

pub fn conteo(codigo: &str, texto: &str) -> Result<f64, Error> {
    let texto = texto.trim();
    if let Some(n) = milesimas(texto) {
        return Ok(f64::from(n) / 1000.0);
    }
    let invalido = || {
        Error::Validacion(format!(
            "El conteo del producto {codigo} no es un número válido."
        ))
    };
    let valor = match decimal::parse(texto, true) {
        Ok(Parseado::Finito(valor)) => valor,
        Ok(Parseado::NoFinito) | Err(()) => return Err(invalido()),
    };
    if valor.es_negativo() {
        return Err(Error::Validacion(format!(
            "El conteo del producto {codigo} no puede ser negativo."
        )));
    }
    let tope = decimal::parse_finito("999999.9995", false).ok_or_else(invalido)?;
    if valor.comparar(&tope) != std::cmp::Ordering::Less {
        return Err(Error::Validacion(TOPE.to_string()));
    }
    valor
        .cuantizar_f64(3)
        .ok_or_else(|| Error::Validacion(TOPE.to_string()))
}

pub fn redondear_valor(n: f64) -> f64 {
    if !n.is_finite() || n.abs() >= 1e25 {
        return 0.0;
    }
    let escalado = n * 1000.0;
    if n.abs() < 1e9 && (escalado.fract().abs() - 0.5).abs() > 0.001 {
        return escalado.round() / 1000.0;
    }
    let Some(valor) = decimal::parse_finito(&n.to_string(), false) else {
        return 0.0;
    };
    valor.cuantizar_f64(3).unwrap_or(0.0)
}

pub fn redondear_texto(texto: &str) -> f64 {
    let limpio = texto.trim().replace(',', ".");
    let valor = match decimal::parse(&limpio, false) {
        Ok(Parseado::Finito(valor)) => valor,
        _ => return 0.0,
    };
    if valor.es_cero() {
        return 0.0;
    }
    valor.cuantizar_f64(3).unwrap_or(0.0)
}

pub fn es_cantidad_texto(texto: &str) -> bool {
    let limpio = texto.trim().replace(',', ".");
    match decimal::parse(&limpio, false) {
        Ok(Parseado::Finito(valor)) => !valor.es_negativo() || valor.es_cero(),
        _ => false,
    }
}

#[pyfunction(name = "cantidad_redondear")]
pub fn redondear(n: f64) -> f64 {
    redondear_valor(n)
}

#[pyfunction(name = "cantidad_redondear_texto")]
pub fn redondear_texto_py(texto: &str) -> f64 {
    redondear_texto(texto)
}

#[pyfunction(name = "cantidad_es_valida")]
pub fn es_cantidad_py(texto: &str) -> bool {
    es_cantidad_texto(texto)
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
    Ok(redondear(numero.max(0.0)))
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

    #[test]
    fn convierte_textos_como_decimal() {
        assert_eq!(conteo("A", "١,٥").unwrap(), 1.5);
        assert_eq!(conteo("A", "2e1").unwrap(), 20.0);
        assert_eq!(conteo("A", "0.0005").unwrap(), 0.001);
        assert_eq!(conteo("A", "999999.9994999999999999").unwrap(), 999999.999);
        assert!(conteo("A", "999999.9995").is_err());
        assert!(conteo("A", "nan").is_err());
        assert_eq!(redondear_texto("2,5"), 2.5);
        assert_eq!(redondear_texto("1_2"), 12.0);
        assert_eq!(redondear_texto("nan"), 0.0);
        assert!(es_cantidad_texto("45e-3"));
        assert!(!es_cantidad_texto("-1"));
    }

    #[test]
    fn redondeo_de_cantidades_conserva_reglas() {
        assert_eq!(redondear_valor(2.9999999), 3.0);
        assert_eq!(redondear_valor(0.1 + 0.2), 0.3);
        assert_eq!(redondear_valor(0.0005), 0.001);
        assert_eq!(redondear_valor(-0.0005), -0.001);
        assert_eq!(redondear_valor(1e30), 0.0);
        assert_eq!(redondear_texto("2,5"), 2.5);
        assert_eq!(redondear_texto("1e300"), 0.0);
    }
}
