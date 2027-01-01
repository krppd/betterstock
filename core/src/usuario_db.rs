use crate::db;
use crate::errores::Error;
use crate::py_util::{campo, python_str_valor};
use pyo3::prelude::*;
use pyo3::types::PyDict;
use rusqlite::OptionalExtension;
use rusqlite::types::Value;
use sha2::{Digest, Sha256};

fn usuario_dict<'py>(
    py: Python<'py>,
    usuario: &str,
    password_hash: &str,
    permiso: &str,
) -> PyResult<Bound<'py, PyDict>> {
    let diccionario = PyDict::new(py);
    diccionario.set_item("usuario", usuario)?;
    diccionario.set_item("password_hash", password_hash)?;
    diccionario.set_item("permiso", permiso)?;
    Ok(diccionario)
}

fn fila_a_tripla(valores: &[Value]) -> (String, String, String) {
    let usuario = python_str_valor(&valores[0]);
    let password_hash = python_str_valor(&valores[1]);
    let permiso = {
        let valor = python_str_valor(&valores[2]);
        if valor.is_empty() {
            "vendedor".to_string()
        } else {
            valor
        }
    };
    (usuario, password_hash, permiso)
}

fn buscar_tripla(
    tx: &rusqlite::Transaction<'_>,
    nombre: &str,
) -> Result<Option<(String, String, String)>, Error> {
    let fila = tx
        .query_row(
            "SELECT usuario, password_hash, permiso FROM usuarios WHERE usuario = ?",
            [nombre],
            |fila| {
                let mut valores = Vec::with_capacity(3);
                for indice in 0..3 {
                    valores.push(fila.get::<_, Value>(indice)?);
                }
                Ok(valores)
            },
        )
        .optional()
        .map_err(db::error_sqlite)?;
    Ok(fila.map(|valores| fila_a_tripla(&valores)))
}

fn verificar_password(password: &str, hash: &str) -> bool {
    if hash.starts_with("$2b$") {
        return bcrypt::verify(password, hash).unwrap_or(false);
    }
    let calculado = hex_sha256(password);
    let a = calculado.as_bytes();
    let b = hash.as_bytes();
    if a.len() != b.len() {
        return false;
    }
    let mut diferencia = 0u8;
    for (x, y) in a.iter().zip(b.iter()) {
        diferencia |= x ^ y;
    }
    diferencia == 0
}

fn hex_sha256(password: &str) -> String {
    let mut hasher = Sha256::new();
    hasher.update(password.as_bytes());
    let resultado = hasher.finalize();
    let mut salida = String::with_capacity(64);
    for byte in resultado {
        salida.push_str(&format!("{byte:02x}"));
    }
    salida
}

fn hash_password(password: &str, costo: u32) -> Result<String, Error> {
    bcrypt::hash_with_result(password, costo)
        .map(|hash| hash.format_for_version(bcrypt::Version::TwoB))
        .map_err(|error| Error::Negocio(error.to_string()))
}

#[pyfunction]
pub fn usuario_listar(py: Python<'_>, ruta: &str) -> PyResult<Vec<Py<PyDict>>> {
    let filas = db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare("SELECT usuario, password_hash, permiso FROM usuarios ORDER BY rowid")
            .map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map([], |fila| {
                let mut valores = Vec::with_capacity(3);
                for indice in 0..3 {
                    valores.push(fila.get::<_, Value>(indice)?);
                }
                Ok(valores)
            })
            .map_err(db::error_sqlite)?;
        let mut salida = Vec::new();
        for fila in filas {
            salida.push(fila.map_err(db::error_sqlite)?);
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))?;
    let mut salida = Vec::with_capacity(filas.len());
    for valores in filas {
        let (usuario, hash, permiso) = fila_a_tripla(&valores);
        salida.push(usuario_dict(py, &usuario, &hash, &permiso)?.unbind());
    }
    Ok(salida)
}

#[pyfunction]
pub fn usuario_buscar(py: Python<'_>, ruta: &str, nombre: &str) -> PyResult<Option<Py<PyDict>>> {
    let fila = db::leer(ruta, |tx| buscar_tripla(tx, nombre)).map_err(|error| error.a_pyerr(py))?;
    match fila {
        Some((usuario, hash, permiso)) => {
            Ok(Some(usuario_dict(py, &usuario, &hash, &permiso)?.unbind()))
        }
        None => Ok(None),
    }
}

#[pyfunction]
pub fn usuario_agregar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<()> {
    let nombre: String = campo(datos, "usuario")?.extract()?;
    let password_hash: String = campo(datos, "password_hash")?.extract()?;
    let permiso: String = campo(datos, "permiso")?.extract()?;
    db::escribir(ruta, |tx| {
        if buscar_tripla(tx, &nombre)?.is_some() {
            return Err(Error::Valor(format!("Ya existe el usuario '{nombre}'.")));
        }
        tx.execute(
            "INSERT INTO usuarios(usuario, password_hash, permiso) VALUES (?, ?, ?)",
            rusqlite::params![&nombre, &password_hash, &permiso],
        )
        .map_err(db::error_sqlite)?;
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn usuario_guardar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<()> {
    let nombre: String = campo(datos, "usuario")?.extract()?;
    let password_hash: String = campo(datos, "password_hash")?.extract()?;
    let permiso: String = campo(datos, "permiso")?.extract()?;
    db::escribir(ruta, |tx| {
        tx.execute(
            "INSERT INTO usuarios(usuario, password_hash, permiso) VALUES (?, ?, ?) \
             ON CONFLICT(usuario) DO UPDATE SET password_hash=excluded.password_hash, \
             permiso=excluded.permiso",
            rusqlite::params![&nombre, &password_hash, &permiso],
        )
        .map_err(db::error_sqlite)?;
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn usuario_crear(
    py: Python<'_>,
    ruta: &str,
    nombre: &str,
    password: &str,
    permiso: &str,
    costo: u32,
) -> PyResult<Py<PyDict>> {
    if nombre.is_empty() {
        return Err(Error::Valor("El nombre de usuario es obligatorio.".to_string()).a_pyerr(py));
    }
    let permiso = if permiso.is_empty() {
        "vendedor"
    } else {
        permiso
    };
    let hash = hash_password(password, costo).map_err(|error| error.a_pyerr(py))?;
    db::escribir(ruta, |tx| {
        if buscar_tripla(tx, nombre)?.is_some() {
            return Err(Error::Valor(format!("Ya existe el usuario '{nombre}'.")));
        }
        tx.execute(
            "INSERT INTO usuarios(usuario, password_hash, permiso) VALUES (?, ?, ?)",
            rusqlite::params![nombre, &hash, permiso],
        )
        .map_err(db::error_sqlite)?;
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))?;
    Ok(usuario_dict(py, nombre, &hash, permiso)?.unbind())
}

#[pyfunction]
pub fn usuario_autenticar(
    py: Python<'_>,
    ruta: &str,
    nombre: &str,
    password: &str,
    costo: u32,
) -> PyResult<Option<Py<PyDict>>> {
    let resultado = db::escribir(ruta, |tx| {
        let Some((usuario, hash, permiso)) = buscar_tripla(tx, nombre)? else {
            return Ok(None);
        };
        if !verificar_password(password, &hash) {
            return Ok(None);
        }
        let hash = if hash.starts_with("$2b$") {
            hash
        } else {
            let nuevo = hash_password(password, costo)?;
            tx.execute(
                "UPDATE usuarios SET password_hash = ? WHERE usuario = ?",
                rusqlite::params![&nuevo, &usuario],
            )
            .map_err(db::error_sqlite)?;
            nuevo
        };
        Ok(Some((usuario, hash, permiso)))
    })
    .map_err(|error| error.a_pyerr(py))?;
    match resultado {
        Some((usuario, hash, permiso)) => {
            Ok(Some(usuario_dict(py, &usuario, &hash, &permiso)?.unbind()))
        }
        None => Ok(None),
    }
}

#[pyfunction]
pub fn usuario_cambiar_password(
    py: Python<'_>,
    ruta: &str,
    nombre: &str,
    actual: &str,
    nueva: &str,
    costo: u32,
) -> PyResult<Py<PyDict>> {
    let resultado = db::escribir(ruta, |tx| {
        let Some((usuario, hash, permiso)) = buscar_tripla(tx, nombre)? else {
            return Err(Error::Valor("No hay una sesión iniciada.".to_string()));
        };
        if !verificar_password(actual, &hash) {
            return Err(Error::Valor(
                "La contraseña actual no es correcta.".to_string(),
            ));
        }
        if nueva.chars().count() < 4 {
            return Err(Error::Valor(
                "La contraseña debe tener al menos 4 caracteres.".to_string(),
            ));
        }
        let nuevo_hash = hash_password(nueva, costo)?;
        tx.execute(
            "UPDATE usuarios SET password_hash = ? WHERE usuario = ?",
            rusqlite::params![&nuevo_hash, &usuario],
        )
        .map_err(db::error_sqlite)?;
        Ok((usuario, nuevo_hash, permiso))
    })
    .map_err(|error| error.a_pyerr(py))?;
    Ok(usuario_dict(py, &resultado.0, &resultado.1, &resultado.2)?.unbind())
}

#[pyfunction]
pub fn usuario_hashear_password(py: Python<'_>, password: &str, costo: u32) -> PyResult<String> {
    hash_password(password, costo).map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn usuario_verificar_password(password: &str, hash: &str) -> bool {
    verificar_password(password, hash)
}

#[pyfunction]
pub fn usuario_hash_viejo(password: &str) -> String {
    hex_sha256(password)
}

#[pyfunction]
pub fn usuario_normalizar(
    py: Python<'_>,
    nombre: &str,
    password_hash: &str,
    permiso: &str,
) -> PyResult<(String, String, String)> {
    if nombre.is_empty() {
        return Err(Error::Valor("El nombre de usuario es obligatorio.".to_string()).a_pyerr(py));
    }
    let permiso = if permiso.is_empty() {
        "vendedor"
    } else {
        permiso
    };
    Ok((
        nombre.to_string(),
        password_hash.to_string(),
        permiso.to_string(),
    ))
}

#[pyfunction]
pub fn usuario_normalizar_permiso(permiso: &str) -> String {
    if permiso == "administrador" || permiso == "vendedor" {
        permiso.to_string()
    } else {
        "vendedor".to_string()
    }
}
