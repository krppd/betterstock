use crate::cantidades;
use crate::decimal;
use crate::dinero::redondear;
use crate::errores::Error;
use crate::ventas::{efectivo, venta_subtotal};
use serde::Serialize;
use serde_json::Value as Json;
use std::collections::HashSet;

pub const PREFIJO_DETALLE_JSON: &str = "J1:";
pub const PREFIJO_PAGOS_JSON: &str = "P1:";
pub const AVISO_CUENTA: &str =
    "Esta operación afecta una cuenta corriente. Usá BetterStock Mensual.";
pub const MENSAJE_DIA_CERRADO: &str = "Esta venta ya no se puede anular: el día está cerrado.";
pub const MENSAJE_PLAZO: &str = "Esta venta ya no se puede anular: pasaron más de 24 horas.";

#[derive(Clone, Debug, PartialEq)]
pub struct Renglon {
    pub codigo: String,
    pub nombre: String,
    pub cantidad: f64,
    pub precio_unitario: f64,
    pub alicuota_iva: f64,
    pub descuento: f64,
}

impl Renglon {
    pub fn nuevo(
        codigo: String,
        nombre: String,
        cantidad: f64,
        precio_unitario: f64,
        alicuota_iva: f64,
        descuento: f64,
    ) -> Self {
        Self {
            codigo,
            nombre,
            cantidad: cantidades::redondear_valor(cantidad),
            precio_unitario,
            alicuota_iva,
            descuento,
        }
    }

    pub fn subtotal(&self) -> f64 {
        venta_subtotal(self.precio_unitario, self.cantidad, self.descuento)
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct Pago {
    pub medio: String,
    pub importe: f64,
    pub datos: String,
    pub recibido: f64,
}

impl Pago {
    pub fn nuevo(medio: String, importe: f64, datos: String, recibido: f64) -> Result<Self, Error> {
        let medio = medio.trim().to_string();
        if medio.is_empty() {
            return Err(Error::Validacion(
                "El pago no tiene medio de pago.".to_string(),
            ));
        }
        let importe = redondear(importe, 2);
        if !importe.is_finite() || importe <= 0.0 {
            return Err(Error::Validacion(
                "El importe del pago debe ser mayor a 0.".to_string(),
            ));
        }
        let recibido = if medio == "efectivo" {
            let recibido = if recibido == 0.0 { importe } else { recibido };
            if !recibido.is_finite() || recibido < importe {
                return Err(Error::Validacion(
                    "El efectivo recibido es menor al importe aplicado.".to_string(),
                ));
            }
            recibido
        } else {
            importe
        };
        Ok(Self {
            medio,
            importe,
            datos: datos.trim().to_string(),
            recibido: redondear(recibido, 2),
        })
    }
}

pub fn es_fiado(codigo: &str) -> bool {
    codigo.trim().to_lowercase() == "fiado"
}

pub fn es_codigo_comodin(codigo: &str) -> bool {
    codigo.starts_with("COMODIN-")
}

pub fn requiere_cuenta(medio: &str, pagos: &[Pago]) -> bool {
    es_fiado(medio) || pagos.iter().any(|pago| es_fiado(&pago.medio))
}

#[derive(Serialize)]
struct RenglonJson<'a> {
    codigo: &'a str,
    nombre: &'a str,
    cantidad: String,
    precio_unitario: f64,
    alicuota_iva: f64,
    descuento: f64,
}

#[derive(Serialize)]
struct PagoJson<'a> {
    medio: &'a str,
    importe: f64,
    datos: &'a str,
    recibido: f64,
}

pub fn cantidad_a_texto(valor: f64) -> String {
    let numero = cantidades::redondear_valor(valor);
    if numero == 0.0 {
        return "0".to_string();
    }
    let texto = format!("{numero:.3}");
    texto
        .trim_end_matches('0')
        .trim_end_matches('.')
        .to_string()
}

fn texto_json(valor: Option<&Json>) -> String {
    match valor {
        None | Some(Json::Null) => String::new(),
        Some(Json::String(texto)) => texto.clone(),
        Some(Json::Bool(valor)) => {
            if *valor {
                "True".to_string()
            } else {
                String::new()
            }
        }
        Some(Json::Number(numero)) => {
            let texto = numero.to_string();
            if texto == "0" { String::new() } else { texto }
        }
        Some(Json::Array(valores)) => {
            if valores.is_empty() {
                String::new()
            } else {
                format!("{valores:?}")
            }
        }
        Some(Json::Object(objeto)) => {
            if objeto.is_empty() {
                String::new()
            } else {
                format!("{objeto:?}")
            }
        }
    }
}

fn numero_json(valor: Option<&Json>, defecto: f64) -> Result<f64, String> {
    let Some(valor) = valor else {
        return Ok(defecto);
    };
    if matches!(valor, Json::Null) {
        return Ok(defecto);
    }
    let texto = match valor {
        Json::String(texto) => texto.trim().to_string(),
        Json::Bool(valor) => {
            if *valor {
                "1".to_string()
            } else {
                "0".to_string()
            }
        }
        Json::Number(numero) => numero.to_string(),
        _ => return Err(format!("Detalle de venta con número inválido: {valor:?}")),
    };
    match decimal::parse_f64(&texto, false) {
        Some(numero) if !numero.is_nan() => Ok(numero),
        _ => Err(format!("Detalle de venta con número inválido: {texto}")),
    }
}

fn cantidad_json(valor: Option<&Json>, defecto: f64) -> Result<f64, String> {
    let Some(valor) = valor else {
        return Ok(defecto);
    };
    if matches!(valor, Json::Null) {
        return Ok(defecto);
    }
    if let Json::Bool(valor) = valor {
        let texto = if *valor { "True" } else { "False" };
        return Err(format!("Detalle de venta con cantidad inválida: {texto}"));
    }
    let texto = match valor {
        Json::String(texto) => texto.trim().replace(',', "."),
        Json::Number(numero) => numero.to_string(),
        _ => return Err(format!("Detalle de venta con cantidad inválida: {valor:?}")),
    };
    match decimal::parse_f64(&texto, false) {
        Some(numero) => Ok(numero),
        None => Err(format!("Detalle de venta con cantidad inválida: {texto}")),
    }
}

fn es_precio_legado(texto: &str) -> bool {
    let Some((entero, decimales)) = texto.split_once('.') else {
        return false;
    };
    if entero.is_empty() || decimales.len() != 2 {
        return false;
    }
    let digito =
        |c: char| c.is_ascii_digit() || decimal::parse_finito(&c.to_string(), false).is_some();
    entero.chars().all(digito) && decimales.chars().all(digito)
}

fn cantidad_legada(texto: &str) -> Option<f64> {
    let limpio = texto.trim().replace(',', ".");
    let numero = decimal::parse_f64(&limpio, false)?;
    Some(cantidades::redondear_valor(numero))
}

fn interpretar_legado(campos: &[String], exigir_precio: bool) -> Option<Renglon> {
    let total = campos.len();
    let inicio = total.min(6);
    for canonico in (4..=inicio).rev() {
        let Some(fin_nombre) = total.checked_sub(canonico).and_then(|v| v.checked_add(2)) else {
            continue;
        };
        if fin_nombre < 2 || fin_nombre + 1 >= total {
            continue;
        }
        let Some(cantidad) = cantidad_legada(&campos[fin_nombre]) else {
            continue;
        };
        let texto_precio = &campos[fin_nombre + 1];
        if exigir_precio && !es_precio_legado(texto_precio) {
            continue;
        }
        let Some(precio) = decimal::parse_f64(texto_precio, false) else {
            continue;
        };
        let mut alicuota = 21.0;
        let mut descuento = 0.0;
        if canonico >= 5 {
            if fin_nombre + 2 >= total {
                continue;
            }
            match decimal::parse_f64(&campos[fin_nombre + 2], false) {
                Some(valor) => alicuota = valor,
                None => continue,
            }
        }
        if canonico >= 6 {
            if fin_nombre + 3 >= total {
                continue;
            }
            match decimal::parse_f64(&campos[fin_nombre + 3], false) {
                Some(valor) => descuento = valor,
                None => continue,
            }
        }
        let nombre = campos[1..fin_nombre].join(";");
        return Some(Renglon::nuevo(
            campos[0].clone(),
            nombre,
            cantidad,
            precio,
            alicuota,
            descuento,
        ));
    }
    None
}

fn leer_renglon_legado(texto: &str) -> Result<Renglon, String> {
    let campos: Vec<String> = texto.split(';').map(str::to_string).collect();
    if campos.len() < 4 {
        return Err(format!("Detalle de venta inválido: {texto:?}"));
    }
    for exigir in [true, false] {
        if let Some(renglon) = interpretar_legado(&campos, exigir) {
            return Ok(renglon);
        }
    }
    Err(format!("Detalle de venta inválido: {texto:?}"))
}

fn leer_detalle_legado(texto: &str) -> Result<Vec<Renglon>, String> {
    let partes: Vec<&str> = texto
        .split('|')
        .filter(|parte| !parte.trim().is_empty())
        .collect();
    let mut renglones = Vec::new();
    let mut indice = 0usize;
    while indice < partes.len() {
        let mut renglon = None;
        for alcance in 0..4 {
            if indice + alcance >= partes.len() {
                break;
            }
            let unido = partes[indice..=indice + alcance].join("|");
            match leer_renglon_legado(&unido) {
                Ok(valor) => {
                    renglon = Some(valor);
                    indice += alcance + 1;
                    break;
                }
                Err(_) => continue,
            }
        }
        match renglon {
            Some(valor) => renglones.push(valor),
            None => {
                return Err(format!("Detalle de venta inválido: {:?}", partes[indice]));
            }
        }
    }
    Ok(renglones)
}

fn leer_detalle_json(texto: &str) -> Result<Vec<Renglon>, String> {
    let datos: Json = serde_json::from_str(&texto[PREFIJO_DETALLE_JSON.len()..])
        .map_err(|error| format!("Detalle de venta con JSON inválido: {error}"))?;
    let Some(items) = datos.as_array() else {
        return Err(
            "Detalle de venta con JSON inválido: no es una lista de renglones.".to_string(),
        );
    };
    let mut renglones = Vec::with_capacity(items.len());
    for item in items {
        let Some(objeto) = item.as_object() else {
            return Err("Detalle de venta con JSON inválido: renglón ilegible.".to_string());
        };
        let codigo = texto_json(objeto.get("codigo"));
        let nombre = texto_json(objeto.get("nombre"));
        let cantidad = cantidad_json(objeto.get("cantidad"), 0.0)?;
        let precio_unitario = numero_json(objeto.get("precio_unitario"), 0.0)?;
        let alicuota_iva = numero_json(objeto.get("alicuota_iva"), 21.0)?;
        let descuento = numero_json(objeto.get("descuento"), 0.0)?;
        renglones.push(Renglon::nuevo(
            codigo,
            nombre,
            cantidad,
            precio_unitario,
            alicuota_iva,
            descuento,
        ));
    }
    Ok(renglones)
}

pub fn leer_detalle(texto: &str) -> Result<Vec<Renglon>, String> {
    if let Some(resto) = texto.strip_prefix(PREFIJO_DETALLE_JSON) {
        match leer_detalle_json(&format!("{PREFIJO_DETALLE_JSON}{resto}")) {
            Ok(renglones) => Ok(renglones),
            Err(error_json) => match leer_detalle_legado(texto) {
                Ok(renglones) => Ok(renglones),
                Err(_) => Err(error_json),
            },
        }
    } else {
        leer_detalle_legado(texto)
    }
}

pub fn serializar_detalle(renglones: &[Renglon]) -> Result<String, Error> {
    let datos: Vec<RenglonJson<'_>> = renglones
        .iter()
        .map(|renglon| RenglonJson {
            codigo: &renglon.codigo,
            nombre: &renglon.nombre,
            cantidad: cantidad_a_texto(renglon.cantidad),
            precio_unitario: renglon.precio_unitario,
            alicuota_iva: renglon.alicuota_iva,
            descuento: renglon.descuento,
        })
        .collect();
    let json = serde_json::to_string(&datos).map_err(|error| {
        Error::Validacion(format!("Detalle de venta con JSON inválido: {error}"))
    })?;
    Ok(format!("{PREFIJO_DETALLE_JSON}{json}"))
}

pub fn serializar_pagos(pagos: &[Pago]) -> Result<String, Error> {
    if pagos.is_empty() {
        return Ok(String::new());
    }
    let datos: Vec<PagoJson<'_>> = pagos
        .iter()
        .map(|pago| PagoJson {
            medio: &pago.medio,
            importe: pago.importe,
            datos: &pago.datos,
            recibido: pago.recibido,
        })
        .collect();
    let json = serde_json::to_string(&datos)
        .map_err(|error| Error::Validacion(format!("Pagos con JSON inválido: {error}")))?;
    Ok(format!("{PREFIJO_PAGOS_JSON}{json}"))
}

fn valor_json_a_f64(valor: Option<&Json>) -> Option<f64> {
    let Some(valor) = valor else {
        return Some(0.0);
    };
    if matches!(valor, Json::Null) {
        return Some(0.0);
    }
    let texto = match valor {
        Json::String(texto) => texto.trim().to_string(),
        Json::Number(numero) => numero.to_string(),
        Json::Bool(valor) => {
            if *valor {
                "1".to_string()
            } else {
                "0".to_string()
            }
        }
        _ => return None,
    };
    if texto.is_empty() {
        return Some(0.0);
    }
    decimal::parse_f64(&texto, false)
}

pub fn leer_pagos(texto: &str) -> Result<Vec<Pago>, String> {
    if texto.is_empty() {
        return Ok(Vec::new());
    }
    let Some(resto) = texto.strip_prefix(PREFIJO_PAGOS_JSON) else {
        return Err(format!("Pagos con formato inválido: {texto:?}"));
    };
    let datos: Json =
        serde_json::from_str(resto).map_err(|error| format!("Pagos con JSON inválido: {error}"))?;
    let Some(items) = datos.as_array() else {
        return Err("Pagos con JSON inválido: no es una lista de pagos.".to_string());
    };
    let mut pagos = Vec::with_capacity(items.len());
    for item in items {
        let Some(objeto) = item.as_object() else {
            return Err("Pagos con JSON inválido: no es un objeto de pago.".to_string());
        };
        let medio = match objeto.get("medio") {
            None | Some(Json::Null) => String::new(),
            Some(Json::String(texto)) => texto.clone(),
            Some(valor) => texto_json(Some(valor)),
        };
        let importe = valor_json_a_f64(objeto.get("importe"))
            .ok_or_else(|| "Pagos con JSON inválido: importe no numérico.".to_string())?;
        let datos_pago = match objeto.get("datos") {
            None | Some(Json::Null) => String::new(),
            Some(Json::String(texto)) => texto.clone(),
            Some(valor) => texto_json(Some(valor)),
        };
        let recibido = valor_json_a_f64(objeto.get("recibido"))
            .ok_or_else(|| "Pagos con JSON inválido: recibido no numérico.".to_string())?;
        let pago =
            Pago::nuevo(medio, importe, datos_pago, recibido).map_err(|error| match error {
                Error::Validacion(mensaje) => format!("Pagos con JSON inválido: {mensaje}"),
                otro => format!("Pagos con JSON inválido: {otro:?}"),
            })?;
        pagos.push(pago);
    }
    Ok(pagos)
}

#[derive(Clone, Debug)]
pub struct Venta {
    pub id: Option<i64>,
    pub fecha: String,
    pub hora: String,
    pub total: f64,
    pub detalle: Vec<Renglon>,
    pub descuento_global: f64,
    pub recargo: f64,
    pub monto_recibido: f64,
    pub vuelto: f64,
    pub estado: String,
    pub medio_pago: String,
    pub datos_pago: String,
    pub usuario: String,
    pub cliente: String,
    pub pagos: Vec<Pago>,
    pub requiere_cuenta: bool,
    pub pagos_explicitos: bool,
}

#[derive(Clone, Debug, Default)]
pub struct CamposVenta {
    pub id: Option<i64>,
    pub fecha: String,
    pub hora: Option<String>,
    pub total: Option<String>,
    pub detalle: Option<String>,
    pub descuento_global: Option<String>,
    pub recargo: Option<String>,
    pub monto_recibido: Option<String>,
    pub vuelto: Option<String>,
    pub estado: Option<String>,
    pub medio_pago: Option<String>,
    pub datos_pago: Option<String>,
    pub usuario: Option<String>,
    pub cliente: Option<String>,
    pub pagos: Option<String>,
}

fn valor_o_cero(valor: Option<&str>) -> Result<f64, String> {
    match valor {
        None | Some("") => Ok(0.0),
        Some(texto) => decimal::parse_f64(texto, false)
            .ok_or_else(|| format!("could not convert string to float: '{texto}'")),
    }
}

impl Venta {
    pub fn desde_campos(campos: CamposVenta) -> Result<Self, String> {
        let fecha = campos.fecha;
        let hora = campos.hora.unwrap_or_default();
        let total = valor_o_cero(campos.total.as_deref())?;
        let detalle = leer_detalle(campos.detalle.as_deref().unwrap_or(""))?;
        let descuento_global = valor_o_cero(campos.descuento_global.as_deref())?;
        let recargo = valor_o_cero(campos.recargo.as_deref())?;
        let monto_recibido = valor_o_cero(campos.monto_recibido.as_deref())?;
        let vuelto = valor_o_cero(campos.vuelto.as_deref())?;
        let estado = campos
            .estado
            .filter(|texto| !texto.is_empty())
            .unwrap_or_else(|| "activa".to_string());
        let medio_pago = campos.medio_pago.unwrap_or_default();
        let datos_pago = campos.datos_pago.unwrap_or_default();
        let usuario = campos.usuario.unwrap_or_default();
        let cliente = campos.cliente.unwrap_or_default().trim().to_string();
        let pagos_crudos = leer_pagos(campos.pagos.as_deref().unwrap_or(""))?;
        let pagos_explicitos = !pagos_crudos.is_empty();
        let requiere_cuenta = requiere_cuenta(&medio_pago, &pagos_crudos);
        let mut pagos = pagos_crudos;
        let mut medio_pago = medio_pago;
        let mut datos_pago = datos_pago;
        let mut monto_recibido = monto_recibido;
        let mut vuelto = vuelto;
        if !pagos.is_empty() {
            let mut medios = HashSet::new();
            for pago in &pagos {
                medios.insert(pago.medio.clone());
            }
            medio_pago = if medios.len() == 1 {
                pagos[0].medio.clone()
            } else {
                "mixto".to_string()
            };
            let textos: Vec<&str> = pagos
                .iter()
                .filter(|pago| !pago.datos.is_empty())
                .map(|pago| pago.datos.as_str())
                .collect();
            datos_pago = textos.join(" + ");
            let efectivos: Vec<(f64, f64)> = pagos
                .iter()
                .filter(|pago| pago.medio == "efectivo")
                .map(|pago| (pago.recibido, pago.importe))
                .collect();
            let (recibido, cambio) = efectivo(efectivos);
            monto_recibido = recibido;
            vuelto = cambio;
        } else if !medio_pago.is_empty() {
            let pago = Pago::nuevo(
                medio_pago.clone(),
                total,
                datos_pago.clone(),
                if monto_recibido == 0.0 {
                    total
                } else {
                    monto_recibido
                },
            )
            .map_err(|error| match error {
                Error::Validacion(mensaje) => mensaje,
                otro => format!("{otro:?}"),
            })?;
            pagos.push(pago);
        }
        Ok(Self {
            id: campos.id,
            fecha,
            hora,
            total,
            detalle,
            descuento_global,
            recargo,
            monto_recibido,
            vuelto,
            estado,
            medio_pago,
            datos_pago,
            usuario,
            cliente,
            pagos,
            requiere_cuenta,
            pagos_explicitos,
        })
    }

    pub fn anulada(&self) -> bool {
        self.estado == "anulada"
    }

    pub fn identificador(&self) -> String {
        format!("{} {}", self.fecha, self.hora)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lee_detalle_json_y_legado() {
        let json = r#"J1:[{"codigo":"1001","nombre":"Cable","cantidad":"3.5","precio_unitario":1000.0,"alicuota_iva":21.0,"descuento":10.0}]"#;
        let renglones = leer_detalle(json).unwrap();
        assert_eq!(renglones.len(), 1);
        assert_eq!(renglones[0].codigo, "1001");
        assert_eq!(renglones[0].cantidad, 3.5);
        assert_eq!(renglones[0].precio_unitario, 1000.0);
        let legado = "1001;Pila;AA | BB;2.5;100.00";
        let renglones = leer_detalle(legado).unwrap();
        assert_eq!(renglones[0].nombre, "Pila;AA | BB");
        assert_eq!(renglones[0].cantidad, 2.5);
        assert_eq!(renglones[0].precio_unitario, 100.0);
    }

    #[test]
    fn serializa_y_relee_detalle_y_pagos() {
        let renglon = Renglon::nuevo(
            "1001".to_string(),
            "Cable".to_string(),
            3.5,
            1000.0,
            21.0,
            10.0,
        );
        let texto = serializar_detalle(&[renglon]).unwrap();
        assert!(texto.contains(r#""cantidad":"3.5""#));
        let releido = leer_detalle(&texto).unwrap();
        assert_eq!(releido[0].cantidad, 3.5);
        let pagos = vec![
            Pago::nuevo("efectivo".to_string(), 60.0, String::new(), 100.0).unwrap(),
            Pago::nuevo("debito".to_string(), 40.0, "1234".to_string(), 0.0).unwrap(),
        ];
        assert!(!requiere_cuenta("", &pagos));
        let texto = serializar_pagos(&pagos).unwrap();
        assert!(texto.starts_with(PREFIJO_PAGOS_JSON));
        let releidos = leer_pagos(&texto).unwrap();
        assert_eq!(releidos, pagos);
        assert!(leer_pagos("P1:{\"x\":1}").is_err());
        assert!(requiere_cuenta(" FIADO ", &[]));
        assert!(requiere_cuenta(
            "",
            &[Pago::nuevo(" fiado ".to_string(), 10.0, String::new(), 0.0).unwrap()]
        ));
    }
}
