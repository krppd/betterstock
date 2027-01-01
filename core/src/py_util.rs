use pyo3::exceptions::PyKeyError;
use pyo3::prelude::*;
use pyo3::types::PyDict;
use rusqlite::types::Value;

pub fn campo<'py>(datos: &Bound<'py, PyDict>, clave: &str) -> PyResult<Bound<'py, PyAny>> {
    datos
        .get_item(clave)?
        .ok_or_else(|| PyKeyError::new_err(clave.to_string()))
}

pub fn python_str_f64(valor: f64) -> String {
    if valor.is_nan() {
        return "nan".to_string();
    }
    if valor.is_infinite() {
        return if valor.is_sign_negative() {
            "-inf".to_string()
        } else {
            "inf".to_string()
        };
    }
    if valor.fract() == 0.0 && valor.abs() < 1e16 {
        if valor.is_sign_negative() && valor == 0.0 {
            "-0.0".to_string()
        } else {
            format!("{valor:.1}")
        }
    } else {
        format!("{valor}")
    }
}

pub fn python_str_valor(valor: &Value) -> String {
    match valor {
        Value::Null => String::new(),
        Value::Text(texto) => texto.clone(),
        Value::Blob(bytes) => format!("b'{}'", String::from_utf8_lossy(bytes)),
        Value::Integer(valor) => valor.to_string(),
        Value::Real(valor) => python_str_f64(*valor),
    }
}

pub fn f64_valor(valor: &Value) -> Option<f64> {
    match valor {
        Value::Null => Some(0.0),
        Value::Integer(valor) => Some(*valor as f64),
        Value::Real(valor) => Some(*valor),
        Value::Text(texto) => crate::decimal::parse_f64(texto.trim(), false),
        Value::Blob(bytes) => std::str::from_utf8(bytes)
            .ok()
            .and_then(|texto| crate::decimal::parse_f64(texto.trim(), false)),
    }
}

pub fn fila_valores(fila: &rusqlite::Row<'_>, cantidad: usize) -> rusqlite::Result<Vec<Value>> {
    let mut valores = Vec::with_capacity(cantidad);
    for indice in 0..cantidad {
        valores.push(fila.get::<_, Value>(indice)?);
    }
    Ok(valores)
}
