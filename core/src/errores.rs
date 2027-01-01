use pyo3::exceptions::PyZeroDivisionError;
use pyo3::prelude::*;

#[derive(Clone, Debug)]
pub enum Error {
    Validacion(String),
    Negocio(String),
    ProductoNoEncontrado(String),
    LimiteStock,
    SinStock(String),
    ZeroDivision(String),
    Valor(String),
    Integridad(String),
    Sqlite(String),
}

impl Error {
    fn excepcion(py: Python<'_>, modulo: &str, clase: &str, args: Vec<Py<PyAny>>) -> PyErr {
        let creada = py
            .import(modulo)
            .and_then(|modulo| modulo.getattr(clase))
            .and_then(|clase| {
                let args = pyo3::types::PyTuple::new(py, args)?;
                clase.call1(args)
            });
        match creada {
            Ok(valor) => PyErr::from_value(valor),
            Err(error) => error,
        }
    }

    pub fn a_pyerr(self, py: Python<'_>) -> PyErr {
        match self {
            Self::Validacion(mensaje) => {
                let arg = pyo3::types::PyString::new(py, &mensaje).into_any().unbind();
                Self::excepcion(py, "services.excepciones", "ErrorValidacion", vec![arg])
            }
            Self::Negocio(mensaje) => {
                let arg = pyo3::types::PyString::new(py, &mensaje).into_any().unbind();
                Self::excepcion(py, "services.excepciones", "ErrorNegocio", vec![arg])
            }
            Self::ProductoNoEncontrado(codigo) => {
                let arg = pyo3::types::PyString::new(py, &codigo).into_any().unbind();
                Self::excepcion(
                    py,
                    "services.excepciones",
                    "ProductoNoEncontradoError",
                    vec![arg],
                )
            }
            Self::LimiteStock => {
                Self::excepcion(py, "services.excepciones", "LimiteStockError", Vec::new())
            }
            Self::SinStock(nombre) => {
                let arg = pyo3::types::PyString::new(py, &nombre).into_any().unbind();
                Self::excepcion(py, "services.excepciones", "SinStockError", vec![arg])
            }
            Self::ZeroDivision(mensaje) => PyZeroDivisionError::new_err(mensaje),
            Self::Valor(mensaje) => pyo3::exceptions::PyValueError::new_err(mensaje),
            Self::Integridad(mensaje) => {
                let arg = pyo3::types::PyString::new(py, &mensaje).into_any().unbind();
                Self::excepcion(py, "sqlite3", "IntegrityError", vec![arg])
            }
            Self::Sqlite(mensaje) => {
                let arg = pyo3::types::PyString::new(py, &mensaje).into_any().unbind();
                Self::excepcion(py, "sqlite3", "OperationalError", vec![arg])
            }
        }
    }
}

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
