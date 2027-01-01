use pyo3::prelude::*;
use pyo3::types::PyTuple;

pub fn excepcion(py: Python<'_>, modulo: &str, clase: &str, args: Bound<'_, PyTuple>) -> PyErr {
    let creada = py
        .import(modulo)
        .and_then(|modulo| modulo.getattr(clase))
        .and_then(|clase| clase.call1(args));
    match creada {
        Ok(valor) => PyErr::from_value(valor),
        Err(error) => error,
    }
}

pub fn error_validacion(py: Python<'_>, mensaje: &str) -> PyErr {
    match PyTuple::new(py, [mensaje]) {
        Ok(args) => excepcion(py, "services.excepciones", "ErrorValidacion", args),
        Err(error) => error,
    }
}

pub fn error_negocio(py: Python<'_>, mensaje: &str) -> PyErr {
    match PyTuple::new(py, [mensaje]) {
        Ok(args) => excepcion(py, "services.excepciones", "ErrorNegocio", args),
        Err(error) => error,
    }
}

pub fn sqlite_integridad(py: Python<'_>, mensaje: &str) -> PyErr {
    match PyTuple::new(py, [mensaje]) {
        Ok(args) => excepcion(py, "sqlite3", "IntegrityError", args),
        Err(error) => error,
    }
}
