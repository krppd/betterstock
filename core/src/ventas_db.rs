use crate::db;
use crate::errores::Error;
use crate::estadisticas_db;
use crate::fecha;
use crate::py_util::{campo as py_campo, python_str_valor};
use crate::venta_dominio::{
    self, AVISO_CUENTA, CamposVenta, MENSAJE_DIA_CERRADO, MENSAJE_PLAZO, Venta,
};
use crate::ventas;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use rusqlite::types::Value;
use rusqlite::{OptionalExtension, Row, Transaction};

const COLUMNAS: &str = "id, fecha, hora, total, detalle, descuento_global, recargo, \
    monto_recibido, vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos";

struct FilaCruda {
    valores: Vec<Value>,
}

fn fila_cruda(fila: &Row<'_>) -> rusqlite::Result<FilaCruda> {
    let mut valores = Vec::with_capacity(14);
    for indice in 1..=14 {
        valores.push(fila.get::<_, Value>(indice)?);
    }
    Ok(FilaCruda { valores })
}

fn valor_a_texto(valor: Value) -> Result<Option<String>, Error> {
    match valor {
        Value::Null => Ok(None),
        Value::Text(texto) => Ok(Some(texto)),
        Value::Blob(bytes) => std::str::from_utf8(&bytes)
            .map(|texto| Some(texto.to_string()))
            .map_err(|error| Error::Negocio(format!("utf-8: {error}"))),
        Value::Integer(valor) => Ok(Some(valor.to_string())),
        Value::Real(valor) => Ok(Some(valor.to_string())),
    }
}

fn campos_de_fila(id: i64, cruda: FilaCruda) -> Result<CamposVenta, Error> {
    let mut valores = cruda.valores.into_iter();
    let mut siguiente = || valor_a_texto(valores.next().unwrap_or(Value::Null));
    Ok(CamposVenta {
        id: Some(id),
        fecha: siguiente()?.unwrap_or_default(),
        hora: siguiente()?,
        total: siguiente()?,
        detalle: siguiente()?,
        descuento_global: siguiente()?,
        recargo: siguiente()?,
        monto_recibido: siguiente()?,
        vuelto: siguiente()?,
        estado: siguiente()?,
        medio_pago: siguiente()?,
        datos_pago: siguiente()?,
        usuario: siguiente()?,
        cliente: siguiente()?,
        pagos: siguiente()?,
    })
}

pub fn fila_venta(tx: &Transaction<'_>, identificador: &str) -> Result<Option<Venta>, Error> {
    fila_venta_con(tx, identificador, false)
}

pub fn fila_venta_con(
    tx: &Transaction<'_>,
    identificador: &str,
    permitir_duplicados: bool,
) -> Result<Option<Venta>, Error> {
    let texto = identificador.trim();
    if !texto.is_empty() && texto.chars().all(|c| c.is_ascii_digit()) {
        let id = texto.parse::<i64>().ok();
        let Some(id) = id else {
            return Ok(None);
        };
        let sql = format!("SELECT {COLUMNAS} FROM ventas WHERE id = ?");
        let fila = tx
            .query_row(&sql, [id], |fila| {
                let id = fila.get::<_, i64>(0)?;
                Ok((id, fila_cruda(fila)?))
            })
            .optional()
            .map_err(db::error_sqlite)?;
        return match fila {
            Some((id, cruda)) => {
                let campos = campos_de_fila(id, cruda)?;
                Ok(Some(
                    Venta::desde_campos(campos).map_err(Error::Validacion)?,
                ))
            }
            None => Ok(None),
        };
    }
    let Some((fecha, hora)) = texto.split_once(' ') else {
        return Ok(None);
    };
    let sql =
        format!("SELECT {COLUMNAS} FROM ventas WHERE fecha = ? AND hora = ? ORDER BY id LIMIT 2");
    let mut sentencia = tx.prepare(&sql).map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map([fecha, hora], |fila| {
            let id = fila.get::<_, i64>(0)?;
            Ok((id, fila_cruda(fila)?))
        })
        .map_err(db::error_sqlite)?;
    let mut ventas = Vec::new();
    for fila in filas {
        let (id, cruda) = fila.map_err(db::error_sqlite)?;
        let campos = campos_de_fila(id, cruda)?;
        ventas.push(Venta::desde_campos(campos).map_err(Error::Validacion)?);
    }
    if ventas.len() > 1 && !permitir_duplicados {
        return Err(Error::Validacion(
            "Hay varias ventas con esa hora. Elegí el ticket en el historial.".to_string(),
        ));
    }
    Ok(ventas.into_iter().next())
}

const COLUMNAS_VENTA_REPO: [&str; 14] = [
    "fecha",
    "hora",
    "total",
    "detalle",
    "descuento_global",
    "recargo",
    "monto_recibido",
    "vuelto",
    "estado",
    "medio_pago",
    "datos_pago",
    "usuario",
    "cliente",
    "pagos",
];

fn paquete_ventas<'py>(
    py: Python<'py>,
    ventas: &[Venta],
    errores: &[estadisticas_db::ErrorLectura],
) -> PyResult<Py<PyDict>> {
    let salida = PyDict::new(py);
    let lista = PyList::empty(py);
    for venta in ventas {
        lista.append(estadisticas_db::agregar_dict_fila(py, venta)?)?;
    }
    salida.set_item("ventas", lista)?;
    salida.set_item("errores", estadisticas_db::errores_dict_py(py, errores)?)?;
    Ok(salida.unbind())
}

#[pyfunction]
#[pyo3(signature = (ruta, desde_iso=None, hasta_iso=None, dia_iso=None))]
pub fn venta_repo_listar(
    py: Python<'_>,
    ruta: &str,
    desde_iso: Option<&str>,
    hasta_iso: Option<&str>,
    dia_iso: Option<&str>,
) -> PyResult<Py<PyDict>> {
    let (ventas, errores) = db::leer(ruta, |tx| {
        if let Some(dia) = dia_iso {
            let sql = format!(
                "SELECT {} FROM ventas WHERE fecha = ? ORDER BY hora DESC",
                ventas_db_columnas()
            );
            estadisticas_db::leer_ventas_sql(tx, &sql, &[&dia])
        } else if let (Some(desde), Some(hasta)) = (desde_iso, hasta_iso) {
            let sql = format!(
                "SELECT {} FROM ventas WHERE fecha BETWEEN ? AND ? ORDER BY id",
                ventas_db_columnas()
            );
            estadisticas_db::leer_ventas_sql(tx, &sql, &[&desde, &hasta])
        } else {
            let sql = format!("SELECT {} FROM ventas ORDER BY id", ventas_db_columnas());
            estadisticas_db::leer_ventas_sql(tx, &sql, &[])
        }
    })
    .map_err(|error| error.a_pyerr(py))?;
    paquete_ventas(py, &ventas, &errores)
}

fn ventas_db_columnas() -> &'static str {
    "id, fecha, hora, total, detalle, descuento_global, recargo, monto_recibido, \
     vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos"
}

fn valores_venta_repo(datos: &Bound<'_, PyDict>) -> PyResult<[String; 14]> {
    let mut salida: [String; 14] = std::array::from_fn(|_| String::new());
    for (indice, columna) in COLUMNAS_VENTA_REPO.iter().enumerate() {
        salida[indice] = py_campo(datos, columna)?.extract()?;
    }
    Ok(salida)
}

fn insertar_venta_repo(tx: &Transaction<'_>, valores: &[String; 14]) -> Result<i64, Error> {
    let cambios = tx
        .execute(
            "INSERT INTO ventas(fecha, hora, total, detalle, descuento_global, recargo, \
             monto_recibido, vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos) \
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rusqlite::params![
                valores[0],
                valores[1],
                valores[2],
                valores[3],
                valores[4],
                valores[5],
                valores[6],
                valores[7],
                valores[8],
                valores[9],
                valores[10],
                valores[11],
                valores[12],
                valores[13],
            ],
        )
        .map_err(db::error_sqlite)?;
    if cambios != 1 {
        return Err(Error::Integridad("No se registró la venta.".to_string()));
    }
    Ok(tx.last_insert_rowid())
}

#[pyfunction]
pub fn venta_repo_agregar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<i64> {
    let valores = valores_venta_repo(datos)?;
    db::escribir(ruta, |tx| insertar_venta_repo(tx, &valores)).map_err(|error| error.a_pyerr(py))
}

fn venta_fila_identificador(
    tx: &Transaction<'_>,
    identificador: &str,
) -> Result<Option<Vec<rusqlite::types::Value>>, Error> {
    let texto = identificador.trim();
    if !texto.is_empty() && texto.chars().all(|c| c.is_ascii_digit()) {
        let id = texto.parse::<i64>().ok();
        let Some(id) = id else {
            return Ok(None);
        };
        let sql = "SELECT id, fecha, hora, total, detalle, descuento_global, recargo, \
             monto_recibido, vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos \
             FROM ventas WHERE id = ?";
        return tx
            .query_row(sql, [id], |fila| {
                let mut valores = Vec::with_capacity(15);
                for indice in 0..15 {
                    valores.push(fila.get::<_, rusqlite::types::Value>(indice)?);
                }
                Ok(valores)
            })
            .optional()
            .map_err(db::error_sqlite);
    }
    let Some((fecha_texto, hora)) = texto.split_once(' ') else {
        return Ok(None);
    };
    let sql = "SELECT id, fecha, hora, total, detalle, descuento_global, recargo, \
         monto_recibido, vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos \
         FROM ventas WHERE fecha = ? AND hora = ? ORDER BY id LIMIT 1";
    tx.query_row(sql, [fecha_texto, hora], |fila| {
        let mut valores = Vec::with_capacity(15);
        for indice in 0..15 {
            valores.push(fila.get::<_, rusqlite::types::Value>(indice)?);
        }
        Ok(valores)
    })
    .optional()
    .map_err(db::error_sqlite)
}

fn campos_venta_repo(valores: &[rusqlite::types::Value]) -> Result<CamposVenta, Error> {
    let id = match &valores[0] {
        rusqlite::types::Value::Integer(valor) => *valor,
        rusqlite::types::Value::Real(valor) => *valor as i64,
        rusqlite::types::Value::Text(texto) => texto.parse::<i64>().unwrap_or(0),
        _ => 0,
    };
    let campo = |indice: usize| -> Result<Option<String>, Error> {
        match &valores[indice] {
            rusqlite::types::Value::Null => Ok(None),
            rusqlite::types::Value::Text(texto) => Ok(Some(texto.clone())),
            rusqlite::types::Value::Blob(bytes) => std::str::from_utf8(bytes)
                .map(|texto| Some(texto.to_string()))
                .map_err(|error| Error::Negocio(format!("utf-8: {error}"))),
            rusqlite::types::Value::Integer(valor) => Ok(Some(valor.to_string())),
            rusqlite::types::Value::Real(_) => Ok(Some(python_str_valor(&valores[indice]))),
        }
    };
    Ok(CamposVenta {
        id: Some(id),
        fecha: campo(1)?.unwrap_or_default(),
        hora: campo(2)?,
        total: campo(3)?,
        detalle: campo(4)?,
        descuento_global: campo(5)?,
        recargo: campo(6)?,
        monto_recibido: campo(7)?,
        vuelto: campo(8)?,
        estado: campo(9)?,
        medio_pago: campo(10)?,
        datos_pago: campo(11)?,
        usuario: campo(12)?,
        cliente: campo(13)?,
        pagos: campo(14)?,
    })
}

#[pyfunction]
pub fn venta_repo_buscar(py: Python<'_>, ruta: &str, identificador: &str) -> PyResult<Py<PyDict>> {
    let (venta, errores) = db::leer(ruta, |tx| {
        let Some(valores) = venta_fila_identificador(tx, identificador)? else {
            return Ok((None, Vec::new()));
        };
        let campos = match campos_venta_repo(&valores) {
            Ok(campos) => campos,
            Err(error) => {
                return Err(error);
            }
        };
        match Venta::desde_campos(campos) {
            Ok(venta) => Ok((Some(venta), Vec::new())),
            Err(motivo) => {
                let id = python_str_valor(&valores[0]);
                let fecha_iso = python_str_valor(&valores[1]);
                let fecha_legible = fecha::formatear_dmy_iso(&fecha_iso).unwrap_or_default();
                let error = estadisticas_db::ErrorLectura {
                    id,
                    fecha: fecha_legible,
                    hora: python_str_valor(&valores[2]),
                    total: python_str_valor(&valores[3]),
                    detalle: python_str_valor(&valores[4]),
                    motivo,
                };
                Ok((None, vec![error]))
            }
        }
    })
    .map_err(|error| error.a_pyerr(py))?;
    let salida = PyDict::new(py);
    match venta {
        Some(venta) => salida.set_item("venta", estadisticas_db::agregar_dict_fila(py, &venta)?)?,
        None => salida.set_item("venta", py.None())?,
    }
    salida.set_item("errores", estadisticas_db::errores_dict_py(py, &errores)?)?;
    Ok(salida.unbind())
}

fn requiere_cuenta_datos(medio_pago: &str, pagos_texto: &str) -> Result<bool, Error> {
    let pagos = venta_dominio::leer_pagos(pagos_texto).map_err(Error::Valor)?;
    Ok(venta_dominio::requiere_cuenta(medio_pago, &pagos))
}

#[pyfunction]
pub fn venta_repo_actualizar(
    py: Python<'_>,
    ruta: &str,
    datos: &Bound<'_, PyDict>,
    referencia: &str,
) -> PyResult<()> {
    let valores = valores_venta_repo(datos)?;
    let nuevo_medio = valores[9].clone();
    let nuevos_pagos = valores[13].clone();
    db::escribir(ruta, |tx| {
        if requiere_cuenta_datos(&nuevo_medio, &nuevos_pagos)? {
            return Err(Error::Valor(AVISO_CUENTA.to_string()));
        }
        let existente = venta_fila_identificador(tx, referencia)?;
        let Some(valores_existentes) = existente else {
            insertar_venta_repo(tx, &valores)?;
            return Ok(());
        };
        let campos = campos_venta_repo(&valores_existentes)?;
        let venta = Venta::desde_campos(campos).map_err(Error::Valor)?;
        if venta.requiere_cuenta {
            return Err(Error::Valor(AVISO_CUENTA.to_string()));
        }
        let id = venta.id.unwrap_or_default();
        tx.execute(
            "UPDATE ventas SET fecha=?, hora=?, total=?, detalle=?, descuento_global=?, \
             recargo=?, monto_recibido=?, vuelto=?, estado=?, medio_pago=?, datos_pago=?, \
             usuario=?, cliente=?, pagos=? WHERE id=?",
            rusqlite::params![
                valores[0],
                valores[1],
                valores[2],
                valores[3],
                valores[4],
                valores[5],
                valores[6],
                valores[7],
                valores[8],
                valores[9],
                valores[10],
                valores[11],
                valores[12],
                valores[13],
                id,
            ],
        )
        .map_err(db::error_sqlite)?;
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
#[pyo3(signature = (ruta=None, fecha_iso="", requiere_cuenta=false, ahora_fecha_iso="", dia_cerrado=None))]
pub fn anulacion_motivo_bloqueo(
    py: Python<'_>,
    ruta: Option<&str>,
    fecha_iso: &str,
    requiere_cuenta: bool,
    ahora_fecha_iso: &str,
    dia_cerrado: Option<bool>,
) -> PyResult<String> {
    if requiere_cuenta {
        return Ok(AVISO_CUENTA.to_string());
    }
    let cerrado = match dia_cerrado {
        Some(valor) => valor,
        None => {
            if let Some(ruta) = ruta {
                db::leer(ruta, |tx| {
                    let existe: Option<i64> = tx
                        .query_row(
                            "SELECT 1 FROM cierres WHERE fecha = ? LIMIT 1",
                            [fecha_iso],
                            |fila| fila.get(0),
                        )
                        .optional()
                        .map_err(db::error_sqlite)?;
                    Ok(existe.is_some())
                })
                .map_err(|error| error.a_pyerr(py))?
            } else {
                false
            }
        }
    };
    if cerrado {
        return Ok(MENSAJE_DIA_CERRADO.to_string());
    }
    if fecha_iso < ahora_fecha_iso {
        return Ok(MENSAJE_PLAZO.to_string());
    }
    Ok(String::new())
}

#[pyfunction]
pub fn anulacion_fuera_de_plazo(fecha_iso: &str, ahora_fecha_iso: &str) -> bool {
    fecha_iso < ahora_fecha_iso
}

#[pyfunction]
pub fn venta_repo_marcar_anulada(py: Python<'_>, ruta: &str, id_venta: i64) -> PyResult<()> {
    db::escribir(ruta, |tx| {
        let existente = venta_fila_identificador(tx, &id_venta.to_string())?;
        let Some(valores) = existente else {
            return Err(Error::Valor(
                "No se encontró la venta indicada.".to_string(),
            ));
        };
        let campos = campos_venta_repo(&valores)?;
        let venta = Venta::desde_campos(campos).map_err(Error::Valor)?;
        if venta.requiere_cuenta {
            return Err(Error::Valor(AVISO_CUENTA.to_string()));
        }
        let cambios = tx
            .execute(
                "UPDATE ventas SET estado = 'anulada' WHERE id = ? AND estado != 'anulada'",
                [id_venta],
            )
            .map_err(db::error_sqlite)?;
        if cambios != 1 {
            return Err(Error::Integridad("No se pudo anular la venta.".to_string()));
        }
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn venta_interpretar_codigo(
    py: Python<'_>,
    ruta: &str,
    texto: &str,
) -> PyResult<(String, f64)> {
    let candidatos = ventas::candidatos(texto);
    if candidatos.len() == 1 {
        return Ok(candidatos[0].clone());
    }
    let existentes = db::leer(ruta, |tx| {
        let mut salida = Vec::new();
        for (codigo, cantidad) in &candidatos {
            let existe: Option<i64> = tx
                .query_row(
                    "SELECT 1 FROM productos WHERE codigo = ? LIMIT 1",
                    [codigo],
                    |fila| fila.get(0),
                )
                .optional()
                .map_err(db::error_sqlite)?;
            if existe.is_some() {
                salida.push((codigo.clone(), *cantidad));
            }
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))?;
    if existentes.is_empty() {
        return Ok(candidatos[0].clone());
    }
    let mut existentes = existentes;
    existentes.sort_by_key(|a| std::cmp::Reverse(a.0.len()));
    Ok(existentes[0].clone())
}

#[pyfunction]
pub fn venta_validar_motivo_anulacion(py: Python<'_>, motivo: &str) -> PyResult<String> {
    let limpio = motivo.trim();
    if limpio.is_empty() {
        return Err(
            Error::Validacion("Escribí el motivo de la anulación.".to_string()).a_pyerr(py),
        );
    }
    Ok(limpio.to_string())
}
