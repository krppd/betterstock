use crate::cantidades::{redondear, stock_fila};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;

const SALDO_MAXIMO: f64 = 999_999.999;
const ERROR_TOPE: &str = "El stock actual no puede superar 999.999,999 unidades.";

type Movimiento = (String, f64);
type Resultado = (Vec<i64>, Vec<String>);

fn excepcion(py: Python<'_>, modulo: &str, clase: &str, args: Bound<'_, PyTuple>) -> PyErr {
    let creada = py
        .import(modulo)
        .and_then(|modulo| modulo.getattr(clase))
        .and_then(|clase| clase.call1(args));
    match creada {
        Ok(valor) => PyErr::from_value(valor),
        Err(error) => error,
    }
}

fn error_validacion(py: Python<'_>, mensaje: &str) -> PyErr {
    match PyTuple::new(py, [mensaje]) {
        Ok(args) => excepcion(py, "services.excepciones", "ErrorValidacion", args),
        Err(error) => error,
    }
}

fn error_negocio(py: Python<'_>, mensaje: &str) -> PyErr {
    match PyTuple::new(py, [mensaje]) {
        Ok(args) => excepcion(py, "services.excepciones", "ErrorNegocio", args),
        Err(error) => error,
    }
}

fn producto_no_encontrado(py: Python<'_>, codigo: &str) -> PyErr {
    match PyTuple::new(py, [codigo]) {
        Ok(args) => excepcion(
            py,
            "services.excepciones",
            "ProductoNoEncontradoError",
            args,
        ),
        Err(error) => error,
    }
}

fn limite_stock(py: Python<'_>) -> PyErr {
    excepcion(
        py,
        "services.excepciones",
        "LimiteStockError",
        PyTuple::empty(py),
    )
}

fn sqlite_integridad(py: Python<'_>, mensaje: &str) -> PyErr {
    match PyTuple::new(py, [mensaje]) {
        Ok(args) => excepcion(py, "sqlite3", "IntegrityError", args),
        Err(error) => error,
    }
}

#[pyfunction]
#[pyo3(signature = (conexion, tipo, fecha_iso, motivo, movimientos, continuar_faltantes=false))]
pub fn stock_movimientos_aplicar(
    py: Python<'_>,
    conexion: &Bound<'_, PyAny>,
    tipo: &str,
    fecha_iso: &str,
    motivo: &str,
    movimientos: Vec<Movimiento>,
    continuar_faltantes: bool,
) -> PyResult<Resultado> {
    if !conexion.getattr("in_transaction")?.is_truthy()? {
        return Err(error_negocio(
            py,
            "Se requiere una transacción de escritura activa.",
        ));
    }
    let salida = match tipo {
        "Salida" => true,
        "Entrada" => false,
        _ => {
            let repr: String = py
                .import("builtins")?
                .getattr("repr")?
                .call1((tipo,))?
                .extract()?;
            return Err(PyValueError::new_err(format!(
                "Tipo de movimiento desconocido: {repr}"
            )));
        }
    };
    let mut ids = Vec::with_capacity(movimientos.len());
    let mut faltantes = Vec::new();
    for (codigo, cantidad) in movimientos {
        let cantidad = redondear(py, cantidad)?;
        if cantidad <= 0.0 {
            return Err(error_validacion(py, "La cantidad debe ser mayor a 0."));
        }
        let fila = conexion.call_method1(
            "execute",
            (
                "SELECT stock_actual FROM productos WHERE codigo = ?",
                (&codigo,),
            ),
        )?;
        let fila = fila.call_method0("fetchone")?;
        if fila.is_none() {
            if continuar_faltantes {
                faltantes.push(codigo);
                continue;
            }
            return Err(producto_no_encontrado(py, &codigo));
        }
        let actual = stock_fila(&fila.get_item(0)?)?;
        let saldo = if salida {
            if cantidad > actual {
                return Err(limite_stock(py));
            }
            let resto = redondear(py, actual - cantidad)?;
            if resto > 0.0 { resto } else { 0.0 }
        } else {
            redondear(py, actual + cantidad)?
        };
        if !saldo.is_finite() {
            return Err(PyValueError::new_err(
                "El stock actual no es una cantidad válida.",
            ));
        }
        if saldo < 0.0 {
            return Err(PyValueError::new_err(
                "El stock actual no puede ser negativa.",
            ));
        }
        if saldo > SALDO_MAXIMO {
            return Err(PyValueError::new_err(ERROR_TOPE));
        }
        let actualizacion = conexion.call_method1(
            "execute",
            (
                "UPDATE productos SET stock_actual = ? WHERE codigo = ?",
                (saldo, &codigo),
            ),
        )?;
        if actualizacion.getattr("rowcount")?.extract::<i64>()? != 1 {
            return Err(sqlite_integridad(
                py,
                "No se actualizó el stock del producto.",
            ));
        }
        let insercion = conexion.call_method1(
            "execute",
            (
                "INSERT INTO movimientos(fecha, codigo_producto, tipo, cantidad, motivo) \
                 VALUES (?, ?, ?, ?, ?)",
                (fecha_iso, &codigo, tipo, cantidad, motivo),
            ),
        )?;
        if insercion.getattr("rowcount")?.extract::<i64>()? != 1 {
            return Err(sqlite_integridad(
                py,
                "No se registró el movimiento de stock.",
            ));
        }
        ids.push(insercion.getattr("lastrowid")?.extract()?);
    }
    Ok((ids, faltantes))
}
