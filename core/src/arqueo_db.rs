use crate::arqueo;
use crate::db;
use crate::decimal;
use crate::dinero::{centavos_validos, desde_centavos, importe_fuera_de_rango};
use crate::errores::Error;
use crate::modelo::validar_movimiento_caja;
use crate::venta_dominio::{self, CamposVenta, Pago, Venta};
use pyo3::prelude::*;
use pyo3::types::PyDict;
use rusqlite::types::Value;
use rusqlite::{Row, Transaction};
use unicode_casefold::UnicodeCaseFold;

pub type DevolucionFila = (f64, String, Vec<f64>);
pub type DevolucionDetalle = (String, String, f64, String, Vec<f64>);
pub type DevolucionesLectura = (Vec<DevolucionFila>, Option<String>);
pub type DevolucionesDetalleLectura = (Vec<DevolucionDetalle>, Option<String>);

#[derive(Clone)]
pub struct Intervalo {
    pub inicio_fecha: String,
    pub inicio_hora: String,
    pub fin_fecha: String,
    pub fin_hora: String,
    pub incluir_fin: bool,
}

impl Intervalo {
    fn contiene(&self, fecha: &str, hora: &str) -> bool {
        if hora.is_empty() {
            return false;
        }
        let punto = (fecha, hora);
        let inicio = (self.inicio_fecha.as_str(), self.inicio_hora.as_str());
        let fin = (self.fin_fecha.as_str(), self.fin_hora.as_str());
        punto >= inicio
            && if self.incluir_fin {
                punto <= fin
            } else {
                punto < fin
            }
    }
}

fn valor_texto(valor: &Value) -> Result<Option<String>, String> {
    match valor {
        Value::Null => Ok(None),
        Value::Text(texto) => Ok(Some(texto.clone())),
        Value::Blob(bytes) => std::str::from_utf8(bytes)
            .map(|texto| Some(texto.to_string()))
            .map_err(|error| format!("utf-8: {error}")),
        Value::Integer(valor) => Ok(Some(valor.to_string())),
        Value::Real(valor) => Ok(Some(valor.to_string())),
    }
}

fn valor_f64(valor: &Value) -> Option<f64> {
    match valor {
        Value::Null => Some(0.0),
        Value::Integer(valor) => Some(*valor as f64),
        Value::Real(valor) => Some(*valor),
        Value::Text(texto) => decimal::parse_f64(texto.trim(), false),
        Value::Blob(bytes) => std::str::from_utf8(bytes)
            .ok()
            .and_then(|texto| decimal::parse_f64(texto.trim(), false)),
    }
}

fn fila_valores(fila: &Row<'_>, cantidad: usize) -> rusqlite::Result<Vec<Value>> {
    let mut valores = Vec::with_capacity(cantidad);
    for indice in 0..cantidad {
        valores.push(fila.get::<_, Value>(indice)?);
    }
    Ok(valores)
}

fn venta_desde_valores(valores: &[Value]) -> Result<Venta, String> {
    let id = match &valores[0] {
        Value::Integer(valor) => *valor,
        Value::Real(valor) => *valor as i64,
        Value::Text(texto) => texto
            .parse::<i64>()
            .map_err(|_| "id inválido".to_string())?,
        _ => 0,
    };
    let campo = |indice: usize| valor_texto(&valores[indice]);
    let campos = CamposVenta {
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
    };
    Venta::desde_campos(campos)
}

fn leer_ventas(
    tx: &Transaction<'_>,
    desde_iso: &str,
    hasta_iso: &str,
    intervalo: Option<&Intervalo>,
    cerrar: bool,
) -> Result<Vec<(bool, f64, Vec<Pago>)>, Error> {
    let sql = "SELECT id, fecha, hora, total, detalle, descuento_global, recargo, \
        monto_recibido, vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos \
        FROM ventas WHERE fecha BETWEEN ? AND ? ORDER BY id";
    let mut sentencia = tx.prepare(sql).map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map([desde_iso, hasta_iso], |fila| fila_valores(fila, 15))
        .map_err(db::error_sqlite)?;
    let mut salida = Vec::new();
    for fila in filas {
        let valores = fila.map_err(db::error_sqlite)?;
        if valor_texto(&valores[9])
            .map_err(Error::Validacion)?
            .as_deref()
            == Some("anulada")
        {
            continue;
        }
        if let Some(intervalo) = intervalo
            && !intervalo.contiene(
                &valor_texto(&valores[1])
                    .map_err(Error::Validacion)?
                    .unwrap_or_default(),
                &valor_texto(&valores[2])
                    .map_err(Error::Validacion)?
                    .unwrap_or_default(),
            )
        {
            continue;
        }
        let venta = match venta_desde_valores(&valores) {
            Ok(venta) if centavos_validos(venta.total).is_some() => venta,
            _ if cerrar => {
                return Err(Error::Validacion(
                    "No se puede cerrar: hay una venta ilegible.".to_string(),
                ));
            }
            _ => continue,
        };
        let pagos = if venta.pagos.is_empty() {
            Vec::new()
        } else {
            venta
                .pagos
                .iter()
                .filter(|pago| !venta_dominio::es_fiado(&pago.medio))
                .cloned()
                .collect()
        };
        salida.push((venta.pagos.is_empty(), venta.total, pagos));
    }
    Ok(salida)
}

fn leer_caja(
    tx: &Transaction<'_>,
    desde_iso: &str,
    hasta_iso: &str,
    intervalo: Option<&Intervalo>,
    cerrar: bool,
) -> Result<Vec<(String, f64, String, String)>, Error> {
    let sql = "SELECT fecha, hora, tipo, concepto, categoria, importe, anulado \
        FROM caja_movimientos WHERE fecha BETWEEN ? AND ? ORDER BY id";
    let mut sentencia = tx.prepare(sql).map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map([desde_iso, hasta_iso], |fila| fila_valores(fila, 7))
        .map_err(db::error_sqlite)?;
    let mut salida = Vec::new();
    for fila in filas {
        let valores = fila.map_err(db::error_sqlite)?;
        let anulado = match &valores[6] {
            Value::Integer(valor) => *valor != 0,
            Value::Text(texto) => matches!(texto.as_str(), "1" | "True" | "true"),
            Value::Real(valor) => *valor != 0.0,
            _ => false,
        };
        if anulado {
            continue;
        }
        let texto = |i: usize| {
            valor_texto(&valores[i])
                .map(Option::unwrap_or_default)
                .map_err(Error::Validacion)
        };
        if let Some(intervalo) = intervalo
            && !intervalo.contiene(&texto(0)?, &texto(1)?)
        {
            continue;
        }
        let tipo = texto(2)?;
        let concepto = texto(3)?;
        let categoria = texto(4)?;
        let importe = valor_f64(&valores[5]).unwrap_or(f64::NAN);
        let importe = match validar_movimiento_caja(&tipo, &concepto, importe) {
            Ok(importe) => importe,
            Err(error) if cerrar => return Err(Error::Validacion(error)),
            Err(_) => continue,
        };
        salida.push((
            tipo,
            importe,
            categoria.trim().case_fold().collect::<String>(),
            concepto.trim().case_fold().collect::<String>(),
        ));
    }
    Ok(salida)
}

fn devolucion_desde_valores(
    valores: &[Value],
    intervalo: Option<&Intervalo>,
) -> Result<Option<DevolucionDetalle>, String> {
    let fecha = valor_texto(&valores[0])?
        .filter(|texto| crate::fecha::parse_iso(texto).is_some())
        .ok_or("fecha de devolución inválida")?;
    let hora = valor_texto(&valores[1])?.unwrap_or_default();
    if intervalo.is_some_and(|periodo| !periodo.contiene(&fecha, &hora)) {
        return Ok(None);
    }
    if valores[5] == Value::Null {
        return Err("devolución sin venta".to_string());
    }
    let total = valor_f64(&valores[2])
        .filter(|n| *n >= 0.0 && centavos_validos(*n).is_some())
        .ok_or("total de devolución inválido")?;
    let medio = valor_texto(&valores[3])?.unwrap_or_default();
    let mut importes = Vec::new();
    if medio == "mixto" {
        for pago in venta_dominio::leer_pagos(&valor_texto(&valores[4])?.unwrap_or_default())? {
            if pago.medio == "efectivo" {
                importes.push(pago.importe);
            }
        }
    }
    Ok(Some((fecha, hora, total, medio, importes)))
}

fn leer_devoluciones_detalle(
    tx: &Transaction<'_>,
    desde_iso: &str,
    hasta_iso: &str,
    intervalo: Option<&Intervalo>,
) -> DevolucionesDetalleLectura {
    let mut salida = Vec::new();
    let preparar = tx.prepare(
        "SELECT d.fecha, d.hora, d.total, v.medio_pago, v.pagos, v.id \
         FROM devoluciones d LEFT JOIN ventas v ON v.id = d.venta_id \
         WHERE d.anulada = 0 AND d.fecha BETWEEN ? AND ?",
    );
    let mut sentencia = match preparar {
        Ok(sentencia) => sentencia,
        Err(error) => return (salida, Some(error.to_string())),
    };
    let filas = match sentencia.query_map([desde_iso, hasta_iso], |fila| fila_valores(fila, 6)) {
        Ok(filas) => filas,
        Err(error) => return (salida, Some(error.to_string())),
    };
    let mut advertencia = None;
    for fila in filas {
        let valores = match fila {
            Ok(valores) => valores,
            Err(error) => return (salida, Some(error.to_string())),
        };
        match devolucion_desde_valores(&valores, intervalo) {
            Ok(Some(detalle)) => salida.push(detalle),
            Ok(None) => {}
            Err(error) => advertencia = Some(error),
        }
    }
    (salida, advertencia)
}

fn leer_devoluciones(
    tx: &Transaction<'_>,
    desde_iso: &str,
    hasta_iso: &str,
    intervalo: Option<&Intervalo>,
) -> DevolucionesLectura {
    let (filas, advertencia) = leer_devoluciones_detalle(tx, desde_iso, hasta_iso, intervalo);
    let filas = filas
        .into_iter()
        .map(|(_, _, total, medio, importes)| (total, medio, importes))
        .collect();
    (filas, advertencia)
}

pub struct ResultadoPeriodo {
    pub medios: std::collections::HashMap<String, i128>,
    pub efectivo: i128,
    pub egresos: f64,
    pub ingresos: f64,
    pub total: i128,
    pub cantidad_ventas: usize,
    pub devoluciones: f64,
    pub advertencia: Option<String>,
}

pub fn calcular_en_transaccion(
    tx: &Transaction<'_>,
    desde_iso: &str,
    hasta_iso: &str,
    intervalo: Option<&Intervalo>,
    con_fondo: bool,
    cerrar: bool,
) -> Result<ResultadoPeriodo, Error> {
    let ventas = leer_ventas(tx, desde_iso, hasta_iso, intervalo, cerrar)?;
    let cantidad_ventas = ventas.len();
    let mut pagos: Vec<(String, f64)> = Vec::new();
    for (pagos_vacios, total, pagos_venta) in ventas {
        if pagos_vacios {
            pagos.push(("sin_registrar".to_string(), total));
        } else {
            for pago in pagos_venta {
                pagos.push((pago.medio, pago.importe));
            }
        }
    }
    let caja = leer_caja(tx, desde_iso, hasta_iso, intervalo, cerrar)?;
    let (reintegros, advertencia) = leer_devoluciones(tx, desde_iso, hasta_iso, intervalo);
    if cerrar && let Some(error) = &advertencia {
        return Err(Error::Validacion(format!(
            "No se pueden conciliar las devoluciones: {error}"
        )));
    }
    let (medios, efectivo, egresos, ingresos, devoluciones) =
        arqueo::calcular(pagos, caja, reintegros, con_fondo)?;
    let total = medios
        .values()
        .copied()
        .try_fold(0i128, i128::checked_add)
        .ok_or_else(importe_fuera_de_rango)?;
    Ok(ResultadoPeriodo {
        medios,
        efectivo,
        egresos,
        ingresos,
        total,
        cantidad_ventas,
        devoluciones,
        advertencia,
    })
}

fn intervalo_de(intervalo: Option<(String, String, String, String, bool)>) -> Option<Intervalo> {
    intervalo.map(
        |(inicio_fecha, inicio_hora, fin_fecha, fin_hora, incluir_fin)| Intervalo {
            inicio_fecha,
            inicio_hora,
            fin_fecha,
            fin_hora,
            incluir_fin,
        },
    )
}

#[pyfunction]
#[pyo3(signature = (ruta, desde_iso, hasta_iso, intervalo=None, con_fondo=false))]
pub fn arqueo_periodo(
    py: Python<'_>,
    ruta: &str,
    desde_iso: &str,
    hasta_iso: &str,
    intervalo: Option<(String, String, String, String, bool)>,
    con_fondo: bool,
) -> PyResult<Py<PyDict>> {
    let intervalo = intervalo_de(intervalo);
    let resultado = db::leer(ruta, |tx| {
        calcular_en_transaccion(
            tx,
            desde_iso,
            hasta_iso,
            intervalo.as_ref(),
            con_fondo,
            false,
        )
    })
    .map_err(|error| error.a_pyerr(py))?;
    let salida = PyDict::new(py);
    let medios = PyDict::new(py);
    for (codigo, importe) in &resultado.medios {
        medios.set_item(codigo, *importe)?;
    }
    salida.set_item("medios", medios)?;
    salida.set_item("efectivo", resultado.efectivo)?;
    salida.set_item("egresos", resultado.egresos)?;
    salida.set_item("ingresos", resultado.ingresos)?;
    salida.set_item("total", desde_centavos(resultado.total))?;
    salida.set_item("cantidad_ventas", resultado.cantidad_ventas as i64)?;
    salida.set_item("devoluciones", resultado.devoluciones)?;
    salida.set_item("advertencia", resultado.advertencia)?;
    Ok(salida.unbind())
}

#[pyfunction]
#[pyo3(signature = (ruta, desde_iso, hasta_iso, intervalo=None))]
pub fn arqueo_devoluciones(
    py: Python<'_>,
    ruta: &str,
    desde_iso: &str,
    hasta_iso: &str,
    intervalo: Option<(String, String, String, String, bool)>,
) -> PyResult<DevolucionesLectura> {
    let intervalo = intervalo_de(intervalo);
    db::leer(ruta, |tx| {
        Ok(leer_devoluciones(
            tx,
            desde_iso,
            hasta_iso,
            intervalo.as_ref(),
        ))
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
#[pyo3(signature = (ruta, desde_iso, hasta_iso, intervalo=None))]
pub fn arqueo_devoluciones_detalle(
    py: Python<'_>,
    ruta: &str,
    desde_iso: &str,
    hasta_iso: &str,
    intervalo: Option<(String, String, String, String, bool)>,
) -> PyResult<DevolucionesDetalleLectura> {
    let intervalo = intervalo_de(intervalo);
    db::leer(ruta, |tx| {
        Ok(leer_devoluciones_detalle(
            tx,
            desde_iso,
            hasta_iso,
            intervalo.as_ref(),
        ))
    })
    .map_err(|error| error.a_pyerr(py))
}
