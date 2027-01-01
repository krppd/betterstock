use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PyString, PyTuple};
use serde_json::{Map, Number, Value};

fn json_a_py<'py>(py: Python<'py>, valor: &Value) -> PyResult<Bound<'py, PyAny>> {
    match valor {
        Value::Null => Ok(py.None().into_bound(py)),
        Value::Bool(valor) => Ok((*valor).into_pyobject(py)?.to_owned().into_any()),
        Value::Number(numero) => {
            if let Some(valor) = numero.as_i64() {
                Ok(valor.into_pyobject(py)?.into_any())
            } else if let Some(valor) = numero.as_f64() {
                Ok(valor.into_pyobject(py)?.into_any())
            } else {
                Ok(py.None().into_bound(py))
            }
        }
        Value::String(texto) => Ok(PyString::new(py, texto).into_any()),
        Value::Array(valores) => {
            let lista = PyList::empty(py);
            for valor in valores {
                lista.append(json_a_py(py, valor)?)?;
            }
            Ok(lista.into_any())
        }
        Value::Object(objeto) => {
            let diccionario = PyDict::new(py);
            for (clave, valor) in objeto {
                diccionario.set_item(clave, json_a_py(py, valor)?)?;
            }
            Ok(diccionario.into_any())
        }
    }
}

fn py_a_json(objeto: &Bound<'_, PyAny>) -> PyResult<Value> {
    if objeto.is_none() {
        return Ok(Value::Null);
    }
    if objeto.is_instance_of::<PyBool>() {
        return Ok(Value::Bool(objeto.extract::<bool>()?));
    }
    if objeto.is_instance_of::<PyInt>() {
        if let Ok(valor) = objeto.extract::<i64>() {
            return Ok(Value::Number(Number::from(valor)));
        }
        return Ok(Value::String(objeto.str()?.extract()?));
    }
    if objeto.is_instance_of::<PyFloat>() {
        let valor: f64 = objeto.extract()?;
        if !valor.is_finite() {
            return Ok(Value::Null);
        }
        return Ok(Value::Number(
            Number::from_f64(valor).unwrap_or(Number::from(0)),
        ));
    }
    if let Ok(texto) = objeto.extract::<String>() {
        return Ok(Value::String(texto));
    }
    if objeto.is_instance_of::<PyList>() || objeto.is_instance_of::<PyTuple>() {
        let mut salida = Vec::new();
        for elemento in objeto.try_iter()? {
            salida.push(py_a_json(&elemento?)?);
        }
        return Ok(Value::Array(salida));
    }
    if let Ok(diccionario) = objeto.cast::<PyDict>() {
        let mut salida = Map::new();
        for (clave, valor) in diccionario.iter() {
            let clave = if let Ok(texto) = clave.extract::<String>() {
                texto
            } else {
                clave.str()?.extract()?
            };
            salida.insert(clave, py_a_json(&valor)?);
        }
        return Ok(Value::Object(salida));
    }
    Ok(Value::String(objeto.str()?.extract()?))
}

#[pyfunction]
pub fn preferencias_parsear(py: Python<'_>, texto: &str) -> PyResult<Py<PyDict>> {
    let salida = PyDict::new(py);
    let Ok(valor) = serde_json::from_str::<Value>(texto) else {
        return Ok(salida.unbind());
    };
    let Value::Object(objeto) = valor else {
        return Ok(salida.unbind());
    };
    for (clave, valor) in objeto {
        salida.set_item(clave, json_a_py(py, &valor)?)?;
    }
    Ok(salida.unbind())
}

#[pyfunction]
pub fn preferencias_serializar(py: Python<'_>, datos: &Bound<'_, PyDict>) -> PyResult<String> {
    let valor = py_a_json(datos.as_any())?;
    let texto = serde_json::to_string_pretty(&valor)
        .map_err(|error| pyo3::exceptions::PyValueError::new_err(error.to_string()))?;
    let _ = py;
    Ok(format!("{texto}\n"))
}
