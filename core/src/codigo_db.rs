use crate::db;
use crate::errores::Error;
use crate::py_util::{fila_valores, python_str_valor};
use hmac::{Hmac, Mac};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use rusqlite::Transaction;
use rusqlite::types::Value;
use sha2::Sha256;

type HmacSha256 = Hmac<Sha256>;
pub const MENSAJE_CODIGO_INVALIDO: &str = "El código no es válido.";
type CodigoActivo = (i64, String, String, String, String, bool);

fn hex_a_bytes(texto: &str) -> Option<Vec<u8>> {
    if !texto.len().is_multiple_of(2) {
        return None;
    }
    let bytes = texto.as_bytes();
    let mut salida = Vec::with_capacity(bytes.len() / 2);
    let valor = |c: u8| match c {
        b'0'..=b'9' => Some(c - b'0'),
        b'a'..=b'f' => Some(c - b'a' + 10),
        b'A'..=b'F' => Some(c - b'A' + 10),
        _ => None,
    };
    let mut indice = 0;
    while indice < bytes.len() {
        let alto = valor(bytes[indice])?;
        let bajo = valor(bytes[indice + 1])?;
        salida.push((alto << 4) | bajo);
        indice += 2;
    }
    Some(salida)
}

fn bytes_a_hex(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut salida = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        salida.push(char::from(HEX[(byte >> 4) as usize]));
        salida.push(char::from(HEX[(byte & 0x0f) as usize]));
    }
    salida
}

fn hmac_sha256(clave: &[u8], datos: &[u8]) -> [u8; 32] {
    let mut mac = HmacSha256::new_from_slice(clave).expect("HMAC acepta cualquier clave");
    mac.update(datos);
    let resultado = mac.finalize().into_bytes();
    let mut salida = [0u8; 32];
    salida.copy_from_slice(&resultado);
    salida
}

fn pbkdf2_sha256(clave: &[u8], sal: &[u8], iteraciones: u32) -> [u8; 32] {
    let mut datos = Vec::with_capacity(sal.len() + 4);
    datos.extend_from_slice(sal);
    datos.extend_from_slice(&1u32.to_be_bytes());
    let mut u = hmac_sha256(clave, &datos);
    let mut resultado = u;
    for _ in 1..iteraciones {
        u = hmac_sha256(clave, &u);
        for indice in 0..32 {
            resultado[indice] ^= u[indice];
        }
    }
    resultado
}

fn comparar_constante(a: &str, b: &str) -> bool {
    let a = a.as_bytes();
    let b = b.as_bytes();
    if a.len() != b.len() {
        return false;
    }
    let mut diferencia = 0u8;
    for (x, y) in a.iter().zip(b.iter()) {
        diferencia |= x ^ y;
    }
    diferencia == 0
}

pub fn buscar_activo_en_tx(
    tx: &Transaction<'_>,
    codigo: &str,
) -> Result<Option<CodigoActivo>, Error> {
    let codigo = codigo.trim();
    if codigo.is_empty() {
        return Ok(None);
    }
    let mut sentencia = tx
        .prepare(
            "SELECT id, etiqueta, hash_codigo, salt, creado, activo \
             FROM codigos_anulacion WHERE activo = 1 ORDER BY id",
        )
        .map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map([], |fila| {
            Ok((
                fila.get::<_, i64>(0)?,
                fila.get::<_, Option<String>>(1)?,
                fila.get::<_, Option<String>>(2)?,
                fila.get::<_, Option<String>>(3)?,
                fila.get::<_, Option<String>>(4)?,
                fila.get::<_, Option<i64>>(5)?,
            ))
        })
        .map_err(db::error_sqlite)?;
    for fila in filas {
        let (id, etiqueta, hash_codigo, salt, creado, activo) = fila.map_err(db::error_sqlite)?;
        let (Some(hash_codigo), Some(salt)) = (hash_codigo, salt) else {
            continue;
        };
        if hash_codigo.is_empty() || salt.is_empty() {
            continue;
        }
        let Some(sal) = hex_a_bytes(&salt) else {
            continue;
        };
        let calculado = bytes_a_hex(&pbkdf2_sha256(codigo.as_bytes(), &sal, 100_000));
        if comparar_constante(&calculado, &hash_codigo) {
            return Ok(Some((
                id,
                etiqueta.unwrap_or_default(),
                hash_codigo,
                salt,
                creado.unwrap_or_default(),
                activo.unwrap_or(1) != 0,
            )));
        }
    }
    Ok(None)
}

pub fn validar_en_tx(tx: &Transaction<'_>, codigo: &str) -> Result<Option<String>, Error> {
    Ok(buscar_activo_en_tx(tx, codigo)?.map(|(_, etiqueta, _, _, _, _)| etiqueta))
}

#[pyfunction]
pub fn codigo_validar(py: Python<'_>, ruta: &str, codigo: &str) -> PyResult<Option<String>> {
    db::leer(ruta, |tx| validar_en_tx(tx, codigo)).map_err(|error| error.a_pyerr(py))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pbkdf2_hmac_sha256_conoce_vector() {
        let salida = bytes_a_hex(&pbkdf2_sha256(b"password", b"salt", 1));
        assert_eq!(
            salida,
            "120fb6cffcf8b32c43e7225256c4f837a86548c92ccc35480805987cb70be17b"
        );
    }
}

fn codigo_dict<'py>(
    py: Python<'py>,
    id: i64,
    etiqueta: &str,
    hash_codigo: &str,
    salt: &str,
    creado: &str,
    activo: bool,
) -> PyResult<Bound<'py, PyDict>> {
    let diccionario = PyDict::new(py);
    diccionario.set_item("identificador", id)?;
    diccionario.set_item("etiqueta", etiqueta)?;
    diccionario.set_item("hash_codigo", hash_codigo)?;
    diccionario.set_item("salt", salt)?;
    diccionario.set_item("creado", creado)?;
    diccionario.set_item("activo", activo)?;
    Ok(diccionario)
}

fn dict_desde_valores<'py>(py: Python<'py>, valores: &[Value]) -> PyResult<Bound<'py, PyDict>> {
    let id = match &valores[0] {
        Value::Integer(valor) => *valor,
        Value::Real(valor) => *valor as i64,
        Value::Text(texto) => texto.parse::<i64>().unwrap_or(0),
        _ => 0,
    };
    let etiqueta = python_str_valor(&valores[1]);
    let hash_codigo = python_str_valor(&valores[2]);
    let salt = python_str_valor(&valores[3]);
    let creado = python_str_valor(&valores[4]);
    let activo = match &valores[5] {
        Value::Integer(valor) => *valor != 0,
        Value::Real(valor) => *valor != 0.0,
        Value::Text(texto) => matches!(texto.as_str(), "1" | "True" | "true"),
        _ => false,
    };
    codigo_dict(py, id, &etiqueta, &hash_codigo, &salt, &creado, activo)
}

#[pyfunction]
pub fn codigo_buscar_activo(
    py: Python<'_>,
    ruta: &str,
    codigo: &str,
) -> PyResult<Option<Py<PyDict>>> {
    let resultado =
        db::leer(ruta, |tx| buscar_activo_en_tx(tx, codigo)).map_err(|error| error.a_pyerr(py))?;
    match resultado {
        Some((id, etiqueta, hash_codigo, salt, creado, activo)) => Ok(Some(
            codigo_dict(py, id, &etiqueta, &hash_codigo, &salt, &creado, activo)?.unbind(),
        )),
        None => Ok(None),
    }
}

#[pyfunction]
pub fn codigo_listar(py: Python<'_>, ruta: &str) -> PyResult<Py<PyList>> {
    let filas = db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare(
                "SELECT id, etiqueta, hash_codigo, salt, creado, activo \
                 FROM codigos_anulacion ORDER BY id",
            )
            .map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map([], |fila| fila_valores(fila, 6))
            .map_err(db::error_sqlite)?;
        let mut salida = Vec::new();
        for fila in filas {
            salida.push(fila.map_err(db::error_sqlite)?);
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))?;
    let lista = PyList::empty(py);
    for valores in filas {
        lista.append(dict_desde_valores(py, &valores)?)?;
    }
    Ok(lista.unbind())
}

fn generar_codigo() -> String {
    const LIMITE: u64 = 10_000_000_000;
    let tope = u64::MAX - (u64::MAX % LIMITE);
    loop {
        let mut bytes = [0u8; 8];
        getrandom::fill(&mut bytes).expect("generador aleatorio disponible");
        let numero = u64::from_le_bytes(bytes);
        if numero < tope {
            return format!("{:010}", numero % LIMITE);
        }
    }
}

fn generar_salt() -> String {
    let mut bytes = [0u8; 16];
    getrandom::fill(&mut bytes).expect("generador aleatorio disponible");
    bytes_a_hex(&bytes)
}

#[pyfunction]
pub fn codigo_generar(
    py: Python<'_>,
    ruta: &str,
    etiqueta: &str,
    creado_iso: &str,
) -> PyResult<(Py<PyDict>, String)> {
    let codigo = generar_codigo();
    let salt = generar_salt();
    let hash_codigo = bytes_a_hex(&pbkdf2_sha256(
        codigo.as_bytes(),
        &hex_a_bytes(&salt).unwrap(),
        100_000,
    ));
    let etiqueta_limpia = etiqueta.trim().to_string();
    let id = db::escribir(ruta, |tx| {
        let cambios = tx
            .execute(
                "INSERT INTO codigos_anulacion(etiqueta, hash_codigo, salt, creado, activo) \
                 VALUES (?, ?, ?, ?, 1)",
                rusqlite::params![&etiqueta_limpia, &hash_codigo, &salt, creado_iso],
            )
            .map_err(db::error_sqlite)?;
        if cambios != 1 {
            return Err(Error::Negocio(
                "No se pudo generar el código de anulación.".to_string(),
            ));
        }
        Ok(tx.last_insert_rowid())
    })
    .map_err(|error| error.a_pyerr(py))?;
    let diccionario = codigo_dict(
        py,
        id,
        &etiqueta_limpia,
        &hash_codigo,
        &salt,
        creado_iso,
        true,
    )?
    .unbind();
    Ok((diccionario, codigo))
}

#[pyfunction]
pub fn codigo_revocar(py: Python<'_>, ruta: &str, identificador: i64) -> PyResult<bool> {
    db::escribir(ruta, |tx| {
        let cambios = tx
            .execute(
                "UPDATE codigos_anulacion SET activo = 0 WHERE id = ?",
                [identificador],
            )
            .map_err(db::error_sqlite)?;
        Ok(cambios > 0)
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn codigo_eliminar(py: Python<'_>, ruta: &str, identificador: i64) -> PyResult<bool> {
    db::escribir(ruta, |tx| {
        let cambios = tx
            .execute(
                "DELETE FROM codigos_anulacion WHERE id = ?",
                [identificador],
            )
            .map_err(db::error_sqlite)?;
        Ok(cambios > 0)
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn codigo_generar_numero() -> String {
    generar_codigo()
}

#[pyfunction]
pub fn codigo_generar_sal() -> String {
    generar_salt()
}

#[pyfunction]
pub fn codigo_hashear(codigo: &str, salt: &str) -> PyResult<String> {
    let Some(sal) = hex_a_bytes(salt.trim()) else {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "non-hexadecimal number found in fromhex() arg",
        ));
    };
    Ok(bytes_a_hex(&pbkdf2_sha256(
        codigo.as_bytes(),
        &sal,
        100_000,
    )))
}

#[pyfunction]
pub fn codigo_verificar(codigo: &str, hash: &str, salt: &str, activo: bool) -> bool {
    if !activo || codigo.is_empty() || hash.is_empty() || salt.is_empty() {
        return false;
    }
    let Some(sal) = hex_a_bytes(salt) else {
        return false;
    };
    let calculado = bytes_a_hex(&pbkdf2_sha256(codigo.as_bytes(), &sal, 100_000));
    comparar_constante(&calculado, hash)
}
