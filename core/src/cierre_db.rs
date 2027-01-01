use crate::arqueo_db::{self, Intervalo, ResultadoPeriodo};
use crate::db;
use crate::decimal;
use crate::dinero::{centavos_validos, desde_centavos, importe_fuera_de_rango, redondear};
use crate::errores::Error;
use crate::fecha;
use crate::py_util::python_str_valor;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use rusqlite::types::Value;
use rusqlite::{OptionalExtension, Row, Transaction};
use std::collections::HashMap;
use unicode_casefold::UnicodeCaseFold;

const COLUMNAS_TURNO: &str = "id, fecha_apertura, hora_apertura, usuario_apertura, fondo_inicial, \
    fecha_cierre, hora_cierre, usuario_cierre, cantidad_ventas, total_esperado, \
    efectivo_esperado, declarado, diferencia, sobrante, faltante, medios, notas, estado";

const ORDEN_MEDIOS: [&str; 5] = [
    "efectivo",
    "debito",
    "credito",
    "mercadopago",
    "transferencia",
];

#[derive(Clone)]
struct TurnoDatos {
    id: i64,
    fecha_apertura: String,
    hora_apertura: String,
    usuario_apertura: String,
    fondo_inicial: f64,
    fecha_cierre: Option<String>,
    hora_cierre: String,
    usuario_cierre: String,
    cantidad_ventas: i64,
    total_esperado: f64,
    efectivo_esperado: f64,
    declarado: f64,
    diferencia: f64,
    sobrante: f64,
    faltante: f64,
    medios: String,
    notas: String,
    estado: String,
}

impl TurnoDatos {
    fn cerrado(&self) -> bool {
        self.estado == "cerrado"
    }
}

fn fila_valores(fila: &Row<'_>, cantidad: usize) -> rusqlite::Result<Vec<Value>> {
    let mut valores = Vec::with_capacity(cantidad);
    for indice in 0..cantidad {
        valores.push(fila.get::<_, Value>(indice)?);
    }
    Ok(valores)
}

fn valor_texto(valor: &Value) -> Result<String, String> {
    match valor {
        Value::Null => Ok(String::new()),
        Value::Text(texto) => Ok(texto.clone()),
        Value::Blob(bytes) => std::str::from_utf8(bytes)
            .map(str::to_string)
            .map_err(|error| format!("utf-8: {error}")),
        Value::Integer(valor) => Ok(valor.to_string()),
        Value::Real(valor) => Ok(valor.to_string()),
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

fn turno_desde_valores(valores: &[Value]) -> Result<TurnoDatos, String> {
    let id = match &valores[0] {
        Value::Integer(valor) => *valor,
        Value::Real(valor) => *valor as i64,
        Value::Text(texto) => texto.parse::<i64>().unwrap_or(0),
        Value::Null => 0,
        Value::Blob(_) => 0,
    };
    let fecha_apertura = valor_texto(&valores[1])?;
    if fecha::parse_iso(&fecha_apertura).is_none() {
        return Err("Fecha de apertura inválida".to_string());
    }
    let fecha_cierre_texto = valor_texto(&valores[5])?;
    let fecha_cierre = if fecha_cierre_texto.is_empty() {
        None
    } else {
        if fecha::parse_iso(&fecha_cierre_texto).is_none() {
            return Err("Fecha de cierre inválida".to_string());
        }
        Some(fecha_cierre_texto)
    };
    let cantidad_ventas = match &valores[8] {
        Value::Integer(valor) => *valor,
        Value::Real(valor) => *valor as i64,
        Value::Text(texto) => texto.trim().parse::<i64>().unwrap_or(0),
        _ => 0,
    };
    Ok(TurnoDatos {
        id,
        fecha_apertura,
        hora_apertura: valor_texto(&valores[2])?,
        usuario_apertura: valor_texto(&valores[3])?.trim().to_string(),
        fondo_inicial: valor_f64(&valores[4])
            .filter(|fondo| *fondo >= 0.0 && centavos_validos(*fondo).is_some())
            .ok_or_else(|| "El fondo inicial del turno no es válido.".to_string())?,
        fecha_cierre,
        hora_cierre: valor_texto(&valores[6])?,
        usuario_cierre: valor_texto(&valores[7])?.trim().to_string(),
        cantidad_ventas,
        total_esperado: valor_f64(&valores[9]).unwrap_or(0.0),
        efectivo_esperado: valor_f64(&valores[10]).unwrap_or(0.0),
        declarado: valor_f64(&valores[11]).unwrap_or(0.0),
        diferencia: valor_f64(&valores[12]).unwrap_or(0.0),
        sobrante: valor_f64(&valores[13]).unwrap_or(0.0),
        faltante: valor_f64(&valores[14]).unwrap_or(0.0),
        medios: valor_texto(&valores[15])?,
        notas: valor_texto(&valores[16])?,
        estado: {
            let estado = valor_texto(&valores[17])?;
            if estado.is_empty() {
                "abierto".to_string()
            } else {
                estado
            }
        },
    })
}

fn leer_turno_abierto(tx: &Transaction<'_>) -> Result<Option<TurnoDatos>, Error> {
    let sql = format!(
        "SELECT {COLUMNAS_TURNO} FROM turnos WHERE estado = 'abierto' ORDER BY id DESC LIMIT 1"
    );
    let fila = tx
        .query_row(&sql, [], |fila| fila_valores(fila, 18))
        .optional()
        .map_err(db::error_sqlite)?;
    fila.map(|valores| turno_desde_valores(&valores).map_err(Error::Validacion))
        .transpose()
}

fn centavos_declarados(importe: f64) -> Result<i128, Error> {
    centavos_validos(importe)
        .filter(|_| importe >= 0.0)
        .ok_or_else(|| Error::Validacion("El efectivo declarado no es válido.".to_string()))
}

fn saldos(
    resultado: &ResultadoPeriodo,
    fondo: f64,
    declarado: i128,
) -> Result<(f64, f64, f64), Error> {
    let fondo = centavos_validos(fondo).ok_or_else(importe_fuera_de_rango)?;
    let total = fondo
        .checked_add(resultado.total)
        .ok_or_else(importe_fuera_de_rango)?;
    let efectivo = fondo
        .checked_add(resultado.medios.get("efectivo").copied().unwrap_or(0))
        .ok_or_else(importe_fuera_de_rango)?;
    let diferencia = declarado
        .checked_sub(efectivo)
        .ok_or_else(importe_fuera_de_rango)?;
    Ok((
        desde_centavos(total),
        desde_centavos(efectivo),
        desde_centavos(diferencia),
    ))
}

fn formatear_importe(cents: i128) -> String {
    let negativo = cents < 0;
    let absoluto = cents.unsigned_abs();
    format!(
        "{}{}.{:02}",
        if negativo { "-" } else { "" },
        absoluto / 100,
        absoluto % 100
    )
}

fn formatear_dos(valor: f64) -> String {
    format!("{valor:.2}")
}

fn medios_texto(medios: &HashMap<String, i128>) -> String {
    let mut partes: Vec<String> = Vec::new();
    for codigo in ORDEN_MEDIOS {
        if let Some(&cents) = medios.get(codigo)
            && cents > 0
        {
            partes.push(format!("{codigo}:{}", formatear_importe(cents)));
        }
    }
    let mut otros: Vec<(&String, &i128)> = medios
        .iter()
        .filter(|(codigo, cents)| !ORDEN_MEDIOS.contains(&codigo.as_str()) && **cents > 0)
        .collect();
    otros.sort_by(|a, b| a.0.cmp(b.0));
    for (codigo, cents) in otros {
        partes.push(format!("{codigo}:{}", formatear_importe(*cents)));
    }
    partes.join(";")
}

fn insertar_turno<'py>(py: Python<'py>, datos: &TurnoDatos) -> PyResult<Bound<'py, PyDict>> {
    let diccionario = PyDict::new(py);
    diccionario.set_item("id_turno", datos.id)?;
    diccionario.set_item("fecha_apertura", &datos.fecha_apertura)?;
    diccionario.set_item("hora_apertura", &datos.hora_apertura)?;
    diccionario.set_item("usuario_apertura", &datos.usuario_apertura)?;
    diccionario.set_item("fondo_inicial", datos.fondo_inicial)?;
    diccionario.set_item("fecha_cierre", datos.fecha_cierre.as_deref())?;
    diccionario.set_item("hora_cierre", &datos.hora_cierre)?;
    diccionario.set_item("usuario_cierre", &datos.usuario_cierre)?;
    diccionario.set_item("cantidad_ventas", datos.cantidad_ventas)?;
    diccionario.set_item("total_esperado", datos.total_esperado)?;
    diccionario.set_item("efectivo_esperado", datos.efectivo_esperado)?;
    diccionario.set_item("declarado", datos.declarado)?;
    diccionario.set_item("diferencia", datos.diferencia)?;
    diccionario.set_item("sobrante", datos.sobrante)?;
    diccionario.set_item("faltante", datos.faltante)?;
    diccionario.set_item("medios", &datos.medios)?;
    diccionario.set_item("notas", &datos.notas)?;
    diccionario.set_item("estado", &datos.estado)?;
    Ok(diccionario)
}

fn insertar_arqueo<'py>(
    py: Python<'py>,
    diccionario: &Bound<'py, PyDict>,
    resultado: &ResultadoPeriodo,
) -> PyResult<()> {
    let medios = PyDict::new(py);
    for (codigo, importe) in &resultado.medios {
        medios.set_item(codigo, *importe)?;
    }
    diccionario.set_item("medios", medios)?;
    diccionario.set_item("efectivo", resultado.efectivo)?;
    diccionario.set_item("egresos", resultado.egresos)?;
    diccionario.set_item("ingresos", resultado.ingresos)?;
    diccionario.set_item("devoluciones", resultado.devoluciones)?;
    diccionario.set_item("cantidad_ventas", resultado.cantidad_ventas as i64)?;
    diccionario.set_item("advertencia", resultado.advertencia.as_deref())?;
    Ok(())
}

fn intervalo_turno(
    fecha_apertura: &str,
    hora_apertura: &str,
    fecha_cierre: Option<&str>,
    hora_cierre: &str,
    cerrado: bool,
    ahora_fecha: &str,
    ahora_hora: &str,
) -> (Intervalo, String, String) {
    if cerrado && let Some(cierre) = fecha_cierre {
        let intervalo = Intervalo {
            inicio_fecha: fecha_apertura.to_string(),
            inicio_hora: hora_apertura.to_string(),
            fin_fecha: cierre.to_string(),
            fin_hora: hora_cierre.to_string(),
            incluir_fin: false,
        };
        return (intervalo, fecha_apertura.to_string(), cierre.to_string());
    }
    if ahora_fecha <= fecha_apertura {
        (
            Intervalo {
                inicio_fecha: fecha_apertura.to_string(),
                inicio_hora: hora_apertura.to_string(),
                fin_fecha: fecha_apertura.to_string(),
                fin_hora: "23:59:59".to_string(),
                incluir_fin: true,
            },
            fecha_apertura.to_string(),
            fecha_apertura.to_string(),
        )
    } else {
        (
            Intervalo {
                inicio_fecha: fecha_apertura.to_string(),
                inicio_hora: hora_apertura.to_string(),
                fin_fecha: ahora_fecha.to_string(),
                fin_hora: ahora_hora.to_string(),
                incluir_fin: true,
            },
            fecha_apertura.to_string(),
            ahora_fecha.to_string(),
        )
    }
}

#[pyfunction]
pub fn cierre_ya_cerrado(py: Python<'_>, ruta: &str, fecha_iso: &str) -> PyResult<bool> {
    db::leer(ruta, |tx| {
        let existe: Option<i64> = tx
            .query_row(
                "SELECT 1 FROM cierres WHERE fecha = ? LIMIT 1",
                [fecha_iso],
                |fila| fila.get::<_, i64>(0),
            )
            .optional()
            .map_err(db::error_sqlite)?;
        Ok(existe.is_some())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
#[pyo3(signature = (ruta, fecha_iso, efectivo_declarado, notas, usuario, hora))]
pub fn cierre_registrar(
    py: Python<'_>,
    ruta: &str,
    fecha_iso: &str,
    efectivo_declarado: f64,
    notas: &str,
    usuario: &str,
    hora: &str,
) -> PyResult<Py<PyDict>> {
    let resultado = db::escribir(ruta, |tx| {
        let existe: Option<i64> = tx
            .query_row(
                "SELECT 1 FROM cierres WHERE fecha = ? LIMIT 1",
                [fecha_iso],
                |fila| fila.get::<_, i64>(0),
            )
            .optional()
            .map_err(db::error_sqlite)?;
        if existe.is_some() {
            return Err(Error::Validacion(
                "Ese día ya tiene un cierre guardado.".to_string(),
            ));
        }
        let declarado_cents = centavos_declarados(efectivo_declarado)?;
        let resultado = arqueo_db::calcular_en_transaccion(
            tx, fecha_iso, fecha_iso, None, false, true,
        )?;
        let (total_esperado, efectivo_esperado, diferencia) =
            saldos(&resultado, 0.0, declarado_cents)?;
        let sobrante = diferencia.max(0.0);
        let faltante = (-diferencia).max(0.0);
        let notas_limpias = notas.trim();
        let usuario_limpio = usuario.trim();
        let medios = medios_texto(&resultado.medios);
        let cantidad_ventas = resultado.cantidad_ventas as i64;
        let cambios = tx
            .execute(
                "INSERT INTO cierres(fecha, hora, cantidad_ventas, total_esperado, \
                 efectivo_esperado, declarado, diferencia, sobrante, faltante, notas, medios, usuario) \
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rusqlite::params![
                    fecha_iso,
                    hora,
                    cantidad_ventas.to_string(),
                    formatear_dos(total_esperado),
                    formatear_dos(efectivo_esperado),
                    formatear_importe(declarado_cents),
                    formatear_dos(diferencia),
                    formatear_dos(sobrante),
                    formatear_dos(faltante),
                    notas_limpias,
                    medios,
                    usuario_limpio,
                ],
            )
            .map_err(|error| Error::Sqlite(error.to_string()))?;
        if cambios != 1 {
            return Err(Error::Negocio("No se pudo guardar el cierre.".to_string()));
        }
        Ok((
            hora.to_string(),
            cantidad_ventas,
            total_esperado,
            efectivo_esperado,
            desde_centavos(declarado_cents),
            diferencia,
            sobrante,
            faltante,
            notas_limpias.to_string(),
            medios,
            usuario_limpio.to_string(),
        ))
    })
    .map_err(|error| error.a_pyerr(py))?;
    let salida = PyDict::new(py);
    salida.set_item("fecha", fecha_iso)?;
    salida.set_item("hora", resultado.0)?;
    salida.set_item("cantidad_ventas", resultado.1)?;
    salida.set_item("total_esperado", resultado.2)?;
    salida.set_item("efectivo_esperado", resultado.3)?;
    salida.set_item("declarado", resultado.4)?;
    salida.set_item("diferencia", resultado.5)?;
    salida.set_item("sobrante", resultado.6)?;
    salida.set_item("faltante", resultado.7)?;
    salida.set_item("notas", resultado.8)?;
    salida.set_item("medios", resultado.9)?;
    salida.set_item("usuario", resultado.10)?;
    Ok(salida.unbind())
}

#[pyfunction]
pub fn turno_abrir(
    py: Python<'_>,
    ruta: &str,
    fecha_iso: &str,
    hora: &str,
    usuario: &str,
    fondo_inicial: f64,
    notas: &str,
) -> PyResult<i64> {
    db::escribir(ruta, |tx| {
        if let Some(abierto) = leer_turno_abierto(tx)? {
            return Err(Error::Validacion(format!(
                "Ya hay un turno abierto por {}.",
                if abierto.usuario_apertura.is_empty() {
                    "otro usuario"
                } else {
                    abierto.usuario_apertura.as_str()
                }
            )));
        }
        if fondo_inicial < 0.0 {
            return Err(Error::Validacion(
                "El fondo inicial no puede ser negativo.".to_string(),
            ));
        }
        if centavos_validos(fondo_inicial).is_none() {
            return Err(Error::Validacion(
                "El fondo inicial no es válido.".to_string(),
            ));
        }
        let fondo = redondear(fondo_inicial, 2);
        let usuario = usuario.trim();
        let notas = notas.trim();
        let cambios = tx
            .execute(
                "INSERT INTO turnos(fecha_apertura, hora_apertura, usuario_apertura, \
                 fondo_inicial, fecha_cierre, hora_cierre, usuario_cierre, cantidad_ventas, \
                 total_esperado, efectivo_esperado, declarado, diferencia, sobrante, faltante, \
                 medios, notas, estado) VALUES (?, ?, ?, ?, '', '', '', '0', '0.00', '0.00', \
                 '0.00', '0.00', '0.00', '0.00', '', ?, 'abierto')",
                rusqlite::params![fecha_iso, hora, usuario, formatear_dos(fondo), notas,],
            )
            .map_err(|error| Error::Sqlite(error.to_string()))?;
        if cambios != 1 {
            return Err(Error::Negocio("No se pudo guardar el turno.".to_string()));
        }
        Ok(tx.last_insert_rowid())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn turno_abierto(py: Python<'_>, ruta: &str) -> PyResult<Option<Py<PyDict>>> {
    let turno = db::leer(ruta, leer_turno_abierto).map_err(|error| error.a_pyerr(py))?;
    match turno {
        None => Ok(None),
        Some(turno) => Ok(Some(insertar_turno(py, &turno)?.unbind())),
    }
}

#[pyfunction]
#[pyo3(signature = (ruta, turno_dto=None, ahora_fecha=None, ahora_hora=None))]
pub fn turno_arqueo(
    py: Python<'_>,
    ruta: &str,
    turno_dto: Option<(String, String, f64, Option<String>, String, bool)>,
    ahora_fecha: Option<&str>,
    ahora_hora: Option<&str>,
) -> PyResult<Py<PyDict>> {
    let ahora_fecha = ahora_fecha.unwrap_or("0001-01-01");
    let ahora_hora = ahora_hora.unwrap_or("00:00:00");
    let (resultado, turno_salida) = db::leer(ruta, |tx| {
        let turno = if let Some((
            fecha_apertura,
            hora_apertura,
            fondo,
            fecha_cierre,
            hora_cierre,
            cerrado,
        )) = turno_dto.as_ref()
        {
            TurnoDatos {
                id: 0,
                fecha_apertura: fecha_apertura.clone(),
                hora_apertura: hora_apertura.clone(),
                usuario_apertura: String::new(),
                fondo_inicial: *fondo,
                fecha_cierre: fecha_cierre.clone(),
                hora_cierre: hora_cierre.clone(),
                usuario_cierre: String::new(),
                cantidad_ventas: 0,
                total_esperado: 0.0,
                efectivo_esperado: 0.0,
                declarado: 0.0,
                diferencia: 0.0,
                sobrante: 0.0,
                faltante: 0.0,
                medios: String::new(),
                notas: String::new(),
                estado: if *cerrado {
                    "cerrado".to_string()
                } else {
                    "abierto".to_string()
                },
            }
        } else {
            let Some(turno) = leer_turno_abierto(tx)? else {
                return Err(Error::Validacion("No hay un turno abierto.".to_string()));
            };
            turno
        };
        let (intervalo, desde, hasta) = intervalo_turno(
            &turno.fecha_apertura,
            &turno.hora_apertura,
            turno.fecha_cierre.as_deref(),
            &turno.hora_cierre,
            turno.cerrado(),
            ahora_fecha,
            ahora_hora,
        );
        let resultado = arqueo_db::calcular_en_transaccion(
            tx,
            &desde,
            &hasta,
            Some(&intervalo),
            turno.fondo_inicial > 0.0,
            false,
        )?;
        let salida = if turno_dto.is_some() {
            None
        } else {
            Some(turno)
        };
        Ok((resultado, salida))
    })
    .map_err(|error| error.a_pyerr(py))?;
    let salida = PyDict::new(py);
    insertar_arqueo(py, &salida, &resultado)?;
    match turno_salida {
        Some(turno) => salida.set_item("turno", insertar_turno(py, &turno)?)?,
        None => salida.set_item("turno", py.None())?,
    }
    Ok(salida.unbind())
}

fn campo<'py>(datos: &Bound<'py, PyDict>, clave: &str) -> PyResult<Bound<'py, PyAny>> {
    datos
        .get_item(clave)?
        .ok_or_else(|| pyo3::exceptions::PyKeyError::new_err(clave.to_string()))
}

#[pyfunction]
pub fn turno_cerrar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<Py<PyDict>> {
    let declarado: f64 = campo(datos, "declarado")?.extract()?;
    let usuario: String = campo(datos, "usuario")?.extract()?;
    let permiso: String = campo(datos, "permiso")?.extract()?;
    let notas: String = campo(datos, "notas")?.extract()?;
    let ahora_fecha: String = campo(datos, "ahora_fecha")?.extract()?;
    let ahora_hora: String = campo(datos, "ahora_hora")?.extract()?;
    let usuario = usuario.as_str();
    let permiso = permiso.as_str();
    let notas = notas.as_str();
    let ahora_fecha = ahora_fecha.as_str();
    let ahora_hora = ahora_hora.as_str();
    let turno = db::escribir(ruta, |tx| {
        let Some(turno) = leer_turno_abierto(tx)? else {
            return Err(Error::Validacion("No hay un turno abierto.".to_string()));
        };
        let usuario_limpio = usuario.trim();
        if !turno.usuario_apertura.trim().is_empty()
            && permiso != "administrador"
            && turno
                .usuario_apertura
                .trim()
                .case_fold()
                .collect::<String>()
                != usuario_limpio.case_fold().collect::<String>()
        {
            return Err(Error::Validacion(
                "Solo quien abrió el turno o un administrador puede cerrarlo.".to_string(),
            ));
        }
        let declarado_cents = centavos_declarados(declarado)?;
        let (intervalo, desde, hasta) = intervalo_turno(
            &turno.fecha_apertura,
            &turno.hora_apertura,
            None,
            "",
            false,
            ahora_fecha,
            ahora_hora,
        );
        let resultado = arqueo_db::calcular_en_transaccion(
            tx,
            &desde,
            &hasta,
            Some(&intervalo),
            turno.fondo_inicial > 0.0,
            true,
        )?;
        let (total_esperado, efectivo_esperado, diferencia) =
            saldos(&resultado, turno.fondo_inicial, declarado_cents)?;
        let sobrante = diferencia.max(0.0);
        let faltante = (-diferencia).max(0.0);
        let medios = medios_texto(&resultado.medios);
        let cambios = tx
            .execute(
                "UPDATE turnos SET fecha_apertura = ?, hora_apertura = ?, \
                 usuario_apertura = ?, fondo_inicial = ?, fecha_cierre = ?, hora_cierre = ?, \
                 usuario_cierre = ?, cantidad_ventas = ?, total_esperado = ?, \
                 efectivo_esperado = ?, declarado = ?, diferencia = ?, sobrante = ?, \
                 faltante = ?, medios = ?, notas = ?, estado = 'cerrado' WHERE id = ?",
                rusqlite::params![
                    &turno.fecha_apertura,
                    &turno.hora_apertura,
                    &turno.usuario_apertura,
                    formatear_dos(redondear(turno.fondo_inicial, 2)),
                    ahora_fecha,
                    ahora_hora,
                    usuario_limpio,
                    (resultado.cantidad_ventas as i64).to_string(),
                    formatear_dos(total_esperado),
                    formatear_dos(efectivo_esperado),
                    formatear_importe(declarado_cents),
                    formatear_dos(diferencia),
                    formatear_dos(sobrante),
                    formatear_dos(faltante),
                    &medios,
                    notas.trim(),
                    turno.id,
                ],
            )
            .map_err(|error| Error::Sqlite(error.to_string()))?;
        if cambios != 1 {
            return Err(Error::Negocio(
                "No se pudo guardar el cierre del turno.".to_string(),
            ));
        }
        Ok(TurnoDatos {
            id: turno.id,
            fecha_apertura: turno.fecha_apertura,
            hora_apertura: turno.hora_apertura,
            usuario_apertura: turno.usuario_apertura,
            fondo_inicial: redondear(turno.fondo_inicial, 2),
            fecha_cierre: Some(ahora_fecha.to_string()),
            hora_cierre: ahora_hora.to_string(),
            usuario_cierre: usuario_limpio.to_string(),
            cantidad_ventas: resultado.cantidad_ventas as i64,
            total_esperado,
            efectivo_esperado,
            declarado: desde_centavos(declarado_cents),
            diferencia,
            sobrante,
            faltante,
            medios,
            notas: notas.trim().to_string(),
            estado: "cerrado".to_string(),
        })
    })
    .map_err(|error| error.a_pyerr(py))?;
    Ok(insertar_turno(py, &turno)?.unbind())
}

const COLUMNAS_CIERRE: [&str; 12] = [
    "fecha",
    "hora",
    "cantidad_ventas",
    "total_esperado",
    "efectivo_esperado",
    "declarado",
    "diferencia",
    "sobrante",
    "faltante",
    "notas",
    "medios",
    "usuario",
];

const COLUMNAS_TURNO_REPO: [&str; 18] = [
    "id",
    "fecha_apertura",
    "hora_apertura",
    "usuario_apertura",
    "fondo_inicial",
    "fecha_cierre",
    "hora_cierre",
    "usuario_cierre",
    "cantidad_ventas",
    "total_esperado",
    "efectivo_esperado",
    "declarado",
    "diferencia",
    "sobrante",
    "faltante",
    "medios",
    "notas",
    "estado",
];

fn dict_cierre<'py>(
    py: Python<'py>,
    valores: &[Value],
) -> Option<(String, String, PyResult<Bound<'py, PyDict>>)> {
    let fecha_iso = python_str_valor(&valores[0]);
    let fecha_legible = fecha::formatear_dmy_iso(&fecha_iso)?;
    let hora = python_str_valor(&valores[1]);
    let diccionario = PyDict::new(py);
    let resultado = (|| -> PyResult<()> {
        for (indice, columna) in COLUMNAS_CIERRE.iter().enumerate() {
            if *columna == "fecha" {
                diccionario.set_item(*columna, &fecha_legible)?;
            } else {
                diccionario.set_item(*columna, python_str_valor(&valores[indice]))?;
            }
        }
        Ok(())
    })();
    Some((fecha_iso, hora, resultado.map(|()| diccionario)))
}

fn consultar_cierres(tx: &Transaction<'_>) -> Result<Vec<Vec<Value>>, Error> {
    let mut sentencia = tx
        .prepare(
            "SELECT fecha, hora, cantidad_ventas, total_esperado, efectivo_esperado, \
             declarado, diferencia, sobrante, faltante, notas, medios, usuario \
             FROM cierres ORDER BY id",
        )
        .map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map([], |fila| fila_valores(fila, 12))
        .map_err(db::error_sqlite)?;
    let mut salida = Vec::new();
    for fila in filas {
        salida.push(fila.map_err(db::error_sqlite)?);
    }
    Ok(salida)
}

#[pyfunction]
pub fn cierre_repo_listar(py: Python<'_>, ruta: &str) -> PyResult<Py<PyList>> {
    let filas = db::leer(ruta, consultar_cierres).map_err(|error| error.a_pyerr(py))?;
    let mut convertidas = Vec::new();
    for valores in filas {
        if let Some((fecha_iso, hora, resultado)) = dict_cierre(py, &valores) {
            convertidas.push((fecha_iso, hora, resultado?));
        }
    }
    convertidas.sort_by(|a, b| a.0.cmp(&b.0).then(a.1.cmp(&b.1)));
    let lista = PyList::empty(py);
    for (_, _, diccionario) in convertidas {
        lista.append(diccionario)?;
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn cierre_repo_del_dia(py: Python<'_>, ruta: &str, dia_iso: &str) -> PyResult<Py<PyList>> {
    let filas = db::leer(ruta, consultar_cierres).map_err(|error| error.a_pyerr(py))?;
    let mut convertidas = Vec::new();
    for valores in filas {
        if let Some((fecha_iso, hora, resultado)) = dict_cierre(py, &valores)
            && fecha_iso == dia_iso
        {
            convertidas.push((fecha_iso, hora, resultado?));
        }
    }
    convertidas.sort_by(|a, b| a.0.cmp(&b.0).then(a.1.cmp(&b.1)));
    convertidas.reverse();
    let lista = PyList::empty(py);
    for (_, _, diccionario) in convertidas {
        lista.append(diccionario)?;
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn cierre_repo_agregar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<()> {
    let mut valores = Vec::with_capacity(12);
    for columna in COLUMNAS_CIERRE {
        valores.push(campo(datos, columna)?.extract::<String>()?);
    }
    db::escribir(ruta, |tx| {
        let cambios = tx
            .execute(
                "INSERT INTO cierres(fecha, hora, cantidad_ventas, total_esperado, \
             efectivo_esperado, declarado, diferencia, sobrante, faltante, notas, medios, usuario) \
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                ],
            )
            .map_err(db::error_sqlite)?;
        if cambios != 1 {
            return Err(Error::Integridad(
                "No se pudo guardar el cierre.".to_string(),
            ));
        }
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}

fn dict_turno_repo<'py>(
    py: Python<'py>,
    valores: &[Value],
) -> Option<PyResult<Bound<'py, PyDict>>> {
    let fecha_apertura = python_str_valor(&valores[1]);
    let fecha_apertura_legible = fecha::formatear_dmy_iso(&fecha_apertura)?;
    let fecha_cierre_texto = python_str_valor(&valores[5]);
    let fecha_cierre_legible = if fecha_cierre_texto.is_empty() {
        String::new()
    } else {
        fecha::formatear_dmy_iso(&fecha_cierre_texto)?
    };
    let diccionario = PyDict::new(py);
    let resultado = (|| -> PyResult<()> {
        for (indice, columna) in COLUMNAS_TURNO_REPO.iter().enumerate() {
            let valor = match *columna {
                "fecha_apertura" => fecha_apertura_legible.clone(),
                "fecha_cierre" => fecha_cierre_legible.clone(),
                _ => python_str_valor(&valores[indice]),
            };
            diccionario.set_item(*columna, valor)?;
        }
        Ok(())
    })();
    Some(resultado.map(|()| diccionario))
}

fn consultar_turnos_repo(tx: &Transaction<'_>) -> Result<Vec<Vec<Value>>, Error> {
    let sql = format!("SELECT {COLUMNAS_TURNO} FROM turnos ORDER BY id");
    let mut sentencia = tx.prepare(&sql).map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map([], |fila| fila_valores(fila, 18))
        .map_err(db::error_sqlite)?;
    let mut salida = Vec::new();
    for fila in filas {
        salida.push(fila.map_err(db::error_sqlite)?);
    }
    Ok(salida)
}

#[pyfunction]
pub fn turno_repo_listar(py: Python<'_>, ruta: &str) -> PyResult<Py<PyList>> {
    let filas = db::leer(ruta, consultar_turnos_repo).map_err(|error| error.a_pyerr(py))?;
    let lista = PyList::empty(py);
    for valores in filas {
        if let Some(resultado) = dict_turno_repo(py, &valores) {
            lista.append(resultado?)?;
        }
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn turno_repo_buscar(
    py: Python<'_>,
    ruta: &str,
    id_turno: i64,
) -> PyResult<Option<Py<PyDict>>> {
    let fila = db::leer(ruta, |tx| {
        let sql = format!("SELECT {COLUMNAS_TURNO} FROM turnos WHERE id = ?");
        tx.query_row(&sql, [id_turno], |fila| fila_valores(fila, 18))
            .optional()
            .map_err(db::error_sqlite)
    })
    .map_err(|error| error.a_pyerr(py))?;
    match fila.and_then(|valores| dict_turno_repo(py, &valores)) {
        Some(resultado) => Ok(Some(resultado?.unbind())),
        None => Ok(None),
    }
}

#[pyfunction]
pub fn turno_repo_abierto(py: Python<'_>, ruta: &str) -> PyResult<Option<Py<PyDict>>> {
    let fila = db::leer(ruta, |tx| {
        let sql = format!(
            "SELECT {COLUMNAS_TURNO} FROM turnos WHERE estado = ? ORDER BY id DESC LIMIT 1"
        );
        tx.query_row(&sql, ["abierto"], |fila| fila_valores(fila, 18))
            .optional()
            .map_err(db::error_sqlite)
    })
    .map_err(|error| error.a_pyerr(py))?;
    match fila.and_then(|valores| dict_turno_repo(py, &valores)) {
        Some(resultado) => Ok(Some(resultado?.unbind())),
        None => Ok(None),
    }
}

const COLUMNAS_TURNO_INSERT: [&str; 17] = [
    "fecha_apertura",
    "hora_apertura",
    "usuario_apertura",
    "fondo_inicial",
    "fecha_cierre",
    "hora_cierre",
    "usuario_cierre",
    "cantidad_ventas",
    "total_esperado",
    "efectivo_esperado",
    "declarado",
    "diferencia",
    "sobrante",
    "faltante",
    "medios",
    "notas",
    "estado",
];

#[pyfunction]
pub fn turno_repo_agregar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<i64> {
    let mut valores = Vec::with_capacity(17);
    for columna in COLUMNAS_TURNO_INSERT {
        valores.push(campo(datos, columna)?.extract::<String>()?);
    }
    db::escribir(ruta, |tx| {
        let cambios = tx
            .execute(
                "INSERT INTO turnos(fecha_apertura, hora_apertura, usuario_apertura, \
             fondo_inicial, fecha_cierre, hora_cierre, usuario_cierre, cantidad_ventas, \
             total_esperado, efectivo_esperado, declarado, diferencia, sobrante, faltante, \
             medios, notas, estado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                    valores[14],
                    valores[15],
                    valores[16],
                ],
            )
            .map_err(db::error_sqlite)?;
        if cambios != 1 {
            return Err(Error::Integridad(
                "No se pudo guardar el turno.".to_string(),
            ));
        }
        Ok(tx.last_insert_rowid())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn turno_repo_actualizar(
    py: Python<'_>,
    ruta: &str,
    datos: &Bound<'_, PyDict>,
) -> PyResult<()> {
    let id_turno: i64 = campo(datos, "id_turno")?.extract()?;
    let mut valores = Vec::with_capacity(17);
    for columna in COLUMNAS_TURNO_INSERT {
        valores.push(campo(datos, columna)?.extract::<String>()?);
    }
    db::escribir(ruta, |tx| {
        let cambios = tx
            .execute(
                "UPDATE turnos SET fecha_apertura = ?, hora_apertura = ?, usuario_apertura = ?, \
             fondo_inicial = ?, fecha_cierre = ?, hora_cierre = ?, usuario_cierre = ?, \
             cantidad_ventas = ?, total_esperado = ?, efectivo_esperado = ?, declarado = ?, \
             diferencia = ?, sobrante = ?, faltante = ?, medios = ?, notas = ?, estado = ? \
             WHERE id = ?",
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
                    valores[14],
                    valores[15],
                    valores[16],
                    id_turno,
                ],
            )
            .map_err(db::error_sqlite)?;
        if cambios != 1 {
            return Err(Error::Integridad(
                "No se pudo guardar el turno.".to_string(),
            ));
        }
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn turno_sugerir_fondo(py: Python<'_>, ruta: &str) -> PyResult<f64> {
    use rusqlite::OptionalExtension;
    let valor = db::leer(ruta, |tx| {
        let fila: Option<f64> = tx
            .query_row(
                "SELECT declarado FROM turnos WHERE estado = 'cerrado' ORDER BY id DESC LIMIT 1",
                [],
                |fila| fila.get(0),
            )
            .optional()
            .map_err(db::error_sqlite)?;
        Ok(fila.unwrap_or(0.0))
    })
    .map_err(|error| error.a_pyerr(py))?;
    Ok(valor)
}
