use crate::cantidades::{redondear, stock_fila};
use crate::errores::{error_negocio, error_validacion, excepcion, sqlite_integridad};
use crate::{cantidades, decimal};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use rusqlite::types::ValueRef;

const SALDO_MAXIMO: f64 = 999_999.999;
const ERROR_TOPE: &str = "El stock actual no puede superar 999.999,999 unidades.";

type Movimiento = (String, f64);
type Resultado = (Vec<i64>, Vec<String>);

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
        let cantidad = redondear(cantidad);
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
            let resto = redondear(actual - cantidad);
            if resto > 0.0 { resto } else { 0.0 }
        } else {
            redondear(actual + cantidad)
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

fn tipo_desconocido(py: Python<'_>, tipo: &str) -> PyErr {
    match py
        .import("builtins")
        .and_then(|builtins| builtins.getattr("repr"))
        .and_then(|repr| repr.call1((tipo,)))
        .and_then(|valor| valor.extract::<String>())
    {
        Ok(repr) => PyValueError::new_err(format!("Tipo de movimiento desconocido: {repr}")),
        Err(error) => error,
    }
}

fn validar_saldo(py: Python<'_>, saldo: f64) -> PyResult<f64> {
    if !saldo.is_finite() {
        return Err(error_validacion(
            py,
            "El stock actual no es una cantidad válida.",
        ));
    }
    if saldo < 0.0 {
        return Err(error_validacion(
            py,
            "El stock actual no puede ser negativa.",
        ));
    }
    if saldo > SALDO_MAXIMO {
        return Err(error_validacion(py, ERROR_TOPE));
    }
    Ok(saldo)
}

#[pyfunction]
pub fn stock_movimiento_registrar(
    conexion: &Bound<'_, PyAny>,
    tipo: &str,
    codigo: &str,
    cantidad: f64,
    fecha_iso: &str,
    motivo: &str,
) -> PyResult<i64> {
    let py = conexion.py();
    if !conexion.getattr("in_transaction")?.is_truthy()? {
        return Err(error_negocio(
            py,
            "Se requiere una transacción de escritura activa.",
        ));
    }
    let cantidad = redondear(cantidad);
    if cantidad < 0.0 {
        return Err(error_validacion(py, "La cantidad no puede ser negativa."));
    }
    let saldo = match tipo {
        "Ajuste" => cantidad,
        "Entrada" | "Salida" => {
            let fila = conexion
                .call_method1(
                    "execute",
                    (
                        "SELECT nombre, stock_actual FROM productos WHERE codigo = ?",
                        (codigo,),
                    ),
                )?
                .call_method0("fetchone")?;
            if fila.is_none() {
                return Err(producto_no_encontrado(py, codigo));
            }
            let actual = stock_fila(&fila.get_item(1)?)?;
            if tipo == "Salida" {
                if cantidad > actual {
                    return Err(limite_stock(py));
                }
                let resto = redondear(actual - cantidad);
                if resto > 0.0 { resto } else { 0.0 }
            } else {
                redondear(actual + cantidad)
            }
        }
        _ => return Err(tipo_desconocido(py, tipo)),
    };
    let saldo = validar_saldo(py, saldo)?;
    let actualizacion = conexion.call_method1(
        "execute",
        (
            "UPDATE productos SET stock_actual = ? WHERE codigo = ?",
            (saldo, codigo),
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
            (fecha_iso, codigo, tipo, cantidad, motivo),
        ),
    )?;
    if insercion.getattr("rowcount")?.extract::<i64>()? != 1 {
        return Err(sqlite_integridad(
            py,
            "No se registró el movimiento de stock.",
        ));
    }
    insercion.getattr("lastrowid")?.extract()
}

pub fn stock_fila_sqlite(valor: ValueRef<'_>) -> f64 {
    let numero = match valor {
        ValueRef::Null | ValueRef::Blob(_) => 0.0,
        ValueRef::Text(bytes) => {
            let texto = std::str::from_utf8(bytes).unwrap_or("");
            decimal::parse_f64(texto.trim(), false).unwrap_or(0.0)
        }
        ValueRef::Integer(valor) => valor as f64,
        ValueRef::Real(valor) => valor,
    };
    cantidades::redondear_valor(numero.max(0.0))
}
