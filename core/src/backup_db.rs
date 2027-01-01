use crate::db::error_sqlite;
use crate::errores::Error;
use pyo3::prelude::*;
use rusqlite::{Connection, OpenFlags, OptionalExtension};

fn abrir_origen(ruta: &str) -> Result<Connection, Error> {
    match Connection::open_with_flags(
        ruta,
        OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX,
    ) {
        Ok(conexion) => {
            let existe = conexion
                .query_row("SELECT 1 FROM sqlite_master LIMIT 1", [], |fila| {
                    fila.get::<_, i64>(0)
                })
                .optional()
                .map_err(error_sqlite)?;
            let _ = existe;
            Ok(conexion)
        }
        Err(_) => Connection::open(ruta).map_err(error_sqlite),
    }
}

#[pyfunction]
pub fn backup_generar(py: Python<'_>, ruta_origen: &str, ruta_destino: &str) -> PyResult<()> {
    let origen = abrir_origen(ruta_origen).map_err(|error| match error {
        Error::Sqlite(mensaje) => Error::Negocio(mensaje).a_pyerr(py),
        otro => otro.a_pyerr(py),
    })?;
    origen
        .backup(
            rusqlite::MAIN_DB,
            ruta_destino,
            None::<fn(rusqlite::backup::Progress)>,
        )
        .map_err(|error| Error::Negocio(error.to_string()).a_pyerr(py))
}

#[pyfunction]
pub fn backup_validar(py: Python<'_>, ruta: &str) -> PyResult<()> {
    let conexion = Connection::open_with_flags(
        ruta,
        OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX,
    )
    .map_err(|error| Error::Negocio(error.to_string()).a_pyerr(py))?;
    conexion
        .query_row("SELECT name FROM sqlite_master LIMIT 1", [], |fila| {
            fila.get::<_, Option<String>>(0)
        })
        .optional()
        .map_err(|error| Error::Negocio(error.to_string()).a_pyerr(py))?;
    let resultado: String = conexion
        .query_row("PRAGMA integrity_check", [], |fila| fila.get(0))
        .map_err(|error| Error::Negocio(error.to_string()).a_pyerr(py))?;
    if resultado.to_lowercase() != "ok" {
        return Err(Error::Negocio("danada".to_string()).a_pyerr(py));
    }
    Ok(())
}
