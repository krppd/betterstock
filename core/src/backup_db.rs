use crate::db::error_sqlite;
use crate::errores::Error;
use pyo3::prelude::*;
use rusqlite::{Connection, OpenFlags, backup::NO_PROGRESS};

fn abrir_origen(ruta: &str) -> Result<Connection, Error> {
    Connection::open_with_flags(
        ruta,
        OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX,
    )
    .map_err(error_sqlite)
}

fn validar(conexion: &Connection) -> Result<(), Error> {
    let resultado: String = conexion
        .query_row("PRAGMA integrity_check", [], |fila| fila.get(0))
        .map_err(error_sqlite)?;
    if resultado != "ok" {
        return Err(Error::Negocio("danada".to_string()));
    }
    conexion
        .prepare("SELECT codigo, nombre FROM productos LIMIT 0")
        .map_err(error_sqlite)?;
    conexion
        .prepare("SELECT fecha, hora, detalle FROM ventas LIMIT 0")
        .map_err(error_sqlite)?;
    Ok(())
}

#[pyfunction]
pub fn backup_generar(py: Python<'_>, ruta_origen: &str, ruta_destino: &str) -> PyResult<()> {
    py.detach(|| {
        let mut origen = abrir_origen(ruta_origen)?;
        let tx = origen.transaction().map_err(error_sqlite)?;
        validar(&tx)?;
        tx.backup(rusqlite::MAIN_DB, ruta_destino, NO_PROGRESS)
            .map_err(error_sqlite)
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn backup_validar(py: Python<'_>, ruta: &str) -> PyResult<()> {
    py.detach(|| validar(&abrir_origen(ruta)?))
        .map_err(|error| error.a_pyerr(py))
}
