use crate::errores::Error;
use crate::schema;
use rusqlite::{Connection, OpenFlags, Transaction, TransactionBehavior};
use std::time::Duration;

pub fn error_sqlite(error: rusqlite::Error) -> Error {
    Error::Sqlite(error.to_string())
}

pub fn abrir_escritura(ruta: &str) -> Result<Connection, Error> {
    let mut conexion = Connection::open(ruta).map_err(error_sqlite)?;
    conexion
        .busy_timeout(Duration::from_millis(5000))
        .map_err(error_sqlite)?;
    conexion
        .pragma_update(None, "journal_mode", "WAL")
        .map_err(error_sqlite)?;
    conexion
        .pragma_update(None, "foreign_keys", "ON")
        .map_err(error_sqlite)?;
    schema::asegurar_version(&mut conexion, ruta)?;
    Ok(conexion)
}

fn abrir_lectura_base(ruta: &str) -> Result<Connection, Error> {
    let conexion = match Connection::open_with_flags(
        ruta,
        OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX,
    ) {
        Ok(conexion) => conexion,
        Err(_) => {
            let conexion = Connection::open(ruta).map_err(error_sqlite)?;
            conexion
                .pragma_update(None, "query_only", "ON")
                .map_err(error_sqlite)?;
            conexion
        }
    };
    conexion
        .busy_timeout(Duration::from_millis(5000))
        .map_err(error_sqlite)?;
    Ok(conexion)
}

pub fn abrir_lectura(ruta: &str) -> Result<Connection, Error> {
    let conexion = abrir_lectura_base(ruta)?;
    let version: i64 = conexion
        .query_row("PRAGMA user_version", [], |fila| fila.get(0))
        .map_err(error_sqlite)?;
    if version < 1 || schema::faltan_columnas_migradas(&conexion) {
        drop(conexion);
        schema::inicializar(ruta)?;
        return abrir_lectura_base(ruta);
    }
    Ok(conexion)
}

pub fn escribir<T, F>(ruta: &str, f: F) -> Result<T, Error>
where
    F: FnOnce(&Transaction<'_>) -> Result<T, Error>,
{
    let mut conexion = abrir_escritura(ruta)?;
    let transaccion = conexion
        .transaction_with_behavior(TransactionBehavior::Immediate)
        .map_err(error_sqlite)?;
    match f(&transaccion) {
        Ok(valor) => {
            transaccion.commit().map_err(error_sqlite)?;
            Ok(valor)
        }
        Err(error) => {
            let _ = transaccion.rollback();
            Err(error)
        }
    }
}

pub fn leer<T, F>(ruta: &str, f: F) -> Result<T, Error>
where
    F: FnOnce(&Transaction<'_>) -> Result<T, Error>,
{
    let mut conexion = abrir_lectura(ruta)?;
    let transaccion = conexion
        .transaction_with_behavior(TransactionBehavior::Deferred)
        .map_err(error_sqlite)?;
    let resultado = f(&transaccion);
    let _ = transaccion.rollback();
    resultado
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn ruta_prueba(nombre: &str) -> String {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        std::env::temp_dir()
            .join(format!(
                "bst_core_{nombre}_{}_{nanos}.db",
                std::process::id()
            ))
            .to_string_lossy()
            .to_string()
    }

    #[test]
    fn escribir_revierte_si_falla_el_commit() {
        let ruta = ruta_prueba("commit");
        let conexion = Connection::open(&ruta).unwrap();
        conexion
            .execute_batch(
                "PRAGMA foreign_keys=ON; \
                 CREATE TABLE padre(id INTEGER PRIMARY KEY); \
                 CREATE TABLE hijo(padre_id INTEGER REFERENCES padre(id) \
                 DEFERRABLE INITIALLY DEFERRED);",
            )
            .unwrap();
        drop(conexion);
        let resultado = escribir(&ruta, |tx| {
            assert_eq!(
                tx.execute("INSERT INTO hijo(padre_id) VALUES (99)", [])
                    .unwrap(),
                1
            );
            let visible: i64 = tx
                .query_row("SELECT padre_id FROM hijo", [], |fila| fila.get(0))
                .unwrap();
            assert_eq!(visible, 99);
            Ok(())
        });
        assert!(
            matches!(resultado, Err(Error::Sqlite(ref error)) if error.contains("FOREIGN KEY")),
            "{resultado:?}"
        );
        let conexion = Connection::open(&ruta).unwrap();
        let cantidad: i64 = conexion
            .query_row("SELECT COUNT(*) FROM hijo", [], |fila| fila.get(0))
            .unwrap();
        assert_eq!(cantidad, 0);
        drop(conexion);
        let _ = fs::remove_file(&ruta);
    }

    #[test]
    fn escribir_revierte_si_el_closure_falla() {
        let ruta = ruta_prueba("rollback");
        schema::inicializar(&ruta).unwrap();
        let resultado: Result<(), Error> = escribir(&ruta, |tx| {
            assert_eq!(
                tx.execute(
                    "INSERT INTO movimientos(fecha,codigo_producto,tipo,cantidad)
                 VALUES ('2026-07-12','A','Entrada',1)",
                    []
                )
                .unwrap(),
                1
            );
            Err(Error::Negocio("fallo".to_string()))
        });
        assert!(
            matches!(resultado, Err(Error::Negocio(ref error)) if error == "fallo"),
            "{resultado:?}"
        );
        let conexion = Connection::open(&ruta).unwrap();
        let cantidad: i64 = conexion
            .query_row("SELECT COUNT(*) FROM movimientos", [], |fila| fila.get(0))
            .unwrap();
        assert_eq!(cantidad, 0);
        drop(conexion);
        let _ = fs::remove_file(&ruta);
    }

    #[test]
    fn leer_no_permite_escrituras() {
        let ruta = ruta_prueba("lectura");
        schema::inicializar(&ruta).unwrap();
        let resultado: Result<(), Error> = leer(&ruta, |tx| {
            tx.execute(
                "INSERT INTO productos(codigo,nombre) VALUES ('A','Agua')",
                [],
            )
            .map_err(error_sqlite)?;
            Ok(())
        });
        assert!(
            matches!(resultado, Err(Error::Sqlite(ref error)) if error.contains("readonly")),
            "{resultado:?}"
        );
        let conexion = Connection::open(&ruta).unwrap();
        let cantidad: i64 = conexion
            .query_row("SELECT COUNT(*) FROM productos", [], |fila| fila.get(0))
            .unwrap();
        assert_eq!(cantidad, 0);
        drop(conexion);
        let _ = fs::remove_file(&ruta);
    }
}
