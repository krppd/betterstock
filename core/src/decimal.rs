use std::cmp::Ordering;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Decimal {
    negativo: bool,
    digitos: Vec<u8>,
    exponente: i64,
}

pub enum Parseado {
    Finito(Decimal),
    NoFinito,
}

pub(crate) fn digito(caracter: char) -> Option<u8> {
    if caracter.is_ascii_digit() {
        return Some(caracter as u8 - b'0');
    }
    let codigo = u32::from(caracter);
    const BLOQUES: [(u32, u32); 21] = [
        (0x0660, 0x0669),
        (0x06F0, 0x06F9),
        (0x07C0, 0x07C9),
        (0x0966, 0x096F),
        (0x09E6, 0x09EF),
        (0x0A66, 0x0A6F),
        (0x0AE6, 0x0AEF),
        (0x0B66, 0x0B6F),
        (0x0BE6, 0x0BEF),
        (0x0C66, 0x0C6F),
        (0x0CE6, 0x0CEF),
        (0x0D66, 0x0D6F),
        (0x0DE6, 0x0DEF),
        (0x0E50, 0x0E59),
        (0x0ED0, 0x0ED9),
        (0x0F20, 0x0F29),
        (0x1040, 0x1049),
        (0x1090, 0x1099),
        (0x17E0, 0x17E9),
        (0x1810, 0x1819),
        (0xFF10, 0xFF19),
    ];
    for (inicio, fin) in BLOQUES {
        if (inicio..=fin).contains(&codigo) {
            return Some((codigo - inicio) as u8);
        }
    }
    if (0x1D7CE..=0x1D7FF).contains(&codigo) {
        return Some(((codigo - 0x1D7CE) % 10) as u8);
    }
    None
}

fn normalizar(mut negativo: bool, mut digitos: Vec<u8>, mut exponente: i64) -> Decimal {
    let inicio = digitos
        .iter()
        .position(|&d| d != 0)
        .unwrap_or(digitos.len());
    if inicio > 0 {
        digitos.drain(..inicio);
    }
    if digitos.is_empty() {
        return Decimal {
            negativo: false,
            digitos,
            exponente: 0,
        };
    }
    while digitos.last() == Some(&0) {
        digitos.pop();
        exponente += 1;
    }
    if digitos.is_empty() {
        negativo = false;
        exponente = 0;
    }
    Decimal {
        negativo,
        digitos,
        exponente,
    }
}

impl Decimal {
    pub fn es_cero(&self) -> bool {
        self.digitos.is_empty()
    }

    pub fn es_negativo(&self) -> bool {
        self.negativo
    }

    pub fn a_f64(&self) -> f64 {
        if self.es_cero() {
            return 0.0;
        }
        let mut texto = String::with_capacity(self.digitos.len() + 24);
        if self.negativo {
            texto.push('-');
        }
        for d in &self.digitos {
            texto.push(char::from(b'0' + *d));
        }
        texto.push('e');
        texto.push_str(&self.exponente.to_string());
        texto.parse::<f64>().unwrap_or(0.0)
    }

    fn comparar_abs(&self, otro: &Self) -> Ordering {
        if self.digitos.is_empty() || otro.digitos.is_empty() {
            return self.digitos.len().cmp(&otro.digitos.len());
        }
        let tope_a = self.exponente + self.digitos.len() as i64;
        let tope_b = otro.exponente + otro.digitos.len() as i64;
        if tope_a != tope_b {
            return tope_a.cmp(&tope_b);
        }
        let largo = self.digitos.len().max(otro.digitos.len());
        for indice in 0..largo {
            let a = self.digitos.get(indice).copied().unwrap_or(0);
            let b = otro.digitos.get(indice).copied().unwrap_or(0);
            if a != b {
                return a.cmp(&b);
            }
        }
        Ordering::Equal
    }

    pub fn comparar(&self, otro: &Self) -> Ordering {
        if self.es_cero() && otro.es_cero() {
            return Ordering::Equal;
        }
        if self.negativo != otro.negativo {
            return if self.negativo {
                Ordering::Less
            } else {
                Ordering::Greater
            };
        }
        let orden = self.comparar_abs(otro);
        if self.negativo {
            orden.reverse()
        } else {
            orden
        }
    }

    fn escalado_digitos(&self, decimales: u32) -> Option<Vec<u8>> {
        if self.es_cero() {
            return Some(vec![0]);
        }
        let cambio = self.exponente + i64::from(decimales);
        let mut resultado;
        if cambio >= 0 {
            if cambio > 1000 {
                return None;
            }
            resultado = self.digitos.clone();
            resultado.extend(std::iter::repeat_n(0, cambio as usize));
        } else {
            let division = (-cambio) as usize;
            if division > 1000 {
                return Some(vec![0]);
            }
            if division > self.digitos.len() {
                return Some(vec![0]);
            }
            let corte = self.digitos.len() - division;
            resultado = self.digitos[..corte].to_vec();
            if resultado.is_empty() {
                resultado.push(0);
            }
            if self.digitos[corte] >= 5 {
                let mut indice = resultado.len();
                let mut acarreo = true;
                while acarreo && indice > 0 {
                    indice -= 1;
                    if resultado[indice] == 9 {
                        resultado[indice] = 0;
                    } else {
                        resultado[indice] += 1;
                        acarreo = false;
                    }
                }
                if acarreo {
                    resultado.insert(0, 1);
                }
            }
        }
        let inicio = resultado
            .iter()
            .position(|&d| d != 0)
            .unwrap_or(resultado.len());
        if inicio > 0 {
            resultado.drain(..inicio);
        }
        if resultado.is_empty() {
            resultado.push(0);
        }
        Some(resultado)
    }

    pub fn a_i128_escalado(&self, decimales: u32) -> Option<i128> {
        let digitos = self.escalado_digitos(decimales)?;
        let mut valor: i128 = 0;
        for d in digitos {
            valor = valor.checked_mul(10)?.checked_add(i128::from(d))?;
        }
        if self.negativo && valor != 0 {
            Some(-valor)
        } else {
            Some(valor)
        }
    }

    pub fn cuantizar_texto(&self, decimales: u32) -> Option<String> {
        let digitos = self.escalado_digitos(decimales)?;
        let n = decimales as usize;
        let mut texto = String::new();
        if self.negativo && digitos.iter().any(|&d| d != 0) {
            texto.push('-');
        }
        let digitos_texto: String = digitos.iter().map(|d| char::from(b'0' + *d)).collect();
        if n == 0 {
            texto.push_str(&digitos_texto);
            return Some(texto);
        }
        if digitos_texto.len() <= n {
            texto.push_str("0.");
            for _ in 0..(n - digitos_texto.len()) {
                texto.push('0');
            }
            texto.push_str(&digitos_texto);
        } else {
            let corte = digitos_texto.len() - n;
            texto.push_str(&digitos_texto[..corte]);
            texto.push('.');
            texto.push_str(&digitos_texto[corte..]);
        }
        Some(texto)
    }

    pub fn cuantizar_f64(&self, decimales: u32) -> Option<f64> {
        if self.es_cero() {
            return Some(0.0);
        }
        if self.exponente.abs() > 1000 {
            return None;
        }
        let texto = self.cuantizar_texto(decimales)?;
        if texto.bytes().filter(u8::is_ascii_digit).count() > 28 {
            return None;
        }
        texto.parse::<f64>().ok()
    }
}

pub fn parse(texto: &str, permitir_coma: bool) -> Result<Parseado, ()> {
    let texto = texto.trim();
    if texto.is_empty() {
        return Err(());
    }
    let mut caracteres = texto.chars().peekable();
    let mut negativo = false;
    match caracteres.peek() {
        Some('+') => {
            caracteres.next();
        }
        Some('-') => {
            negativo = true;
            caracteres.next();
        }
        _ => {}
    }
    let resto: String = caracteres.clone().collect();
    let minusculas = resto.to_ascii_lowercase();
    if matches!(
        minusculas.as_str(),
        "nan" | "snan" | "inf" | "infinity" | "+nan" | "-nan"
    ) {
        return Ok(Parseado::NoFinito);
    }
    let mut digitos: Vec<u8> = Vec::new();
    let mut fraccionarios = 0i64;
    let mut vistos_punto = false;
    let mut hubo_digito = false;
    let mut ultimo_guion_bajo = false;
    let mut hay_exponente = false;
    while let Some(caracter) = caracteres.next() {
        if caracter == '_' {
            if !hubo_digito || ultimo_guion_bajo {
                return Err(());
            }
            match caracteres.peek() {
                Some(siguiente) if digito(*siguiente).is_some() => {
                    ultimo_guion_bajo = true;
                    continue;
                }
                _ => return Err(()),
            }
        }
        if caracter == '.' || (permitir_coma && caracter == ',') {
            if vistos_punto {
                return Err(());
            }
            vistos_punto = true;
            ultimo_guion_bajo = false;
            continue;
        }
        if let Some(d) = digito(caracter) {
            hubo_digito = true;
            ultimo_guion_bajo = false;
            digitos.push(d);
            if vistos_punto {
                fraccionarios = fraccionarios.checked_add(1).ok_or(())?;
            }
            continue;
        }
        if caracter == 'e' || caracter == 'E' {
            hay_exponente = true;
            break;
        }
        return Err(());
    }
    if !hubo_digito {
        return Err(());
    }
    let mut exponente = 0i64;
    if hay_exponente {
        let mut signo_exp = 1i64;
        match caracteres.peek() {
            Some('+') => {
                caracteres.next();
            }
            Some('-') => {
                signo_exp = -1;
                caracteres.next();
            }
            _ => {}
        }
        let mut hubo_exp = false;
        let mut exp = 0i64;
        let mut ultimo_guion_bajo = false;
        while let Some(caracter) = caracteres.next() {
            if caracter == '_' {
                if !hubo_exp || ultimo_guion_bajo {
                    return Err(());
                }
                match caracteres.peek() {
                    Some(siguiente) if digito(*siguiente).is_some() => {
                        ultimo_guion_bajo = true;
                        continue;
                    }
                    _ => return Err(()),
                }
            }
            let Some(d) = digito(caracter) else {
                return Err(());
            };
            hubo_exp = true;
            ultimo_guion_bajo = false;
            exp = exp
                .checked_mul(10)
                .and_then(|v| v.checked_add(i64::from(d)))
                .ok_or(())?;
            if exp > 1_000_000 {
                exp = 1_000_000;
            }
        }
        if !hubo_exp {
            return Err(());
        }
        exponente = signo_exp * exp;
    }
    let exponente = exponente.checked_sub(fraccionarios).ok_or(())?;
    Ok(Parseado::Finito(normalizar(negativo, digitos, exponente)))
}

pub fn parse_finito(texto: &str, permitir_coma: bool) -> Option<Decimal> {
    match parse(texto, permitir_coma) {
        Ok(Parseado::Finito(valor)) => Some(valor),
        _ => None,
    }
}

pub fn parse_f64(texto: &str, permitir_coma: bool) -> Option<f64> {
    match parse(texto, permitir_coma) {
        Ok(Parseado::Finito(valor)) => Some(valor.a_f64()),
        Ok(Parseado::NoFinito) => {
            let limpio = texto.trim().to_ascii_lowercase();
            if limpio.contains("nan") {
                Some(f64::NAN)
            } else {
                Some(if limpio.starts_with('-') {
                    f64::NEG_INFINITY
                } else {
                    f64::INFINITY
                })
            }
        }
        Err(()) => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn redondea_decimal_hacia_arriba() {
        let valor = parse_finito("999999.9994999999999999", false).unwrap();
        let tope = parse_finito("999999.9995", false).unwrap();
        assert_eq!(valor.comparar(&tope), Ordering::Less);
        assert_eq!(valor.cuantizar_f64(3), Some(999999.999));
        assert_eq!(
            parse_finito("0.0005", false).unwrap().cuantizar_f64(3),
            Some(0.001)
        );
        assert_eq!(
            parse_finito("1.005", false).unwrap().a_i128_escalado(2),
            Some(101)
        );
        assert_eq!(
            parse_finito("-1.005", false).unwrap().a_i128_escalado(2),
            Some(-101)
        );
    }

    #[test]
    fn lee_digitos_y_separadores() {
        assert_eq!(parse_f64("١,٥", true), Some(1.5));
        assert_eq!(parse_f64("1_000.25", false), Some(1000.25));
        assert_eq!(parse_f64("2e1", true), Some(20.0));
        assert_eq!(parse_f64("1e999", false), Some(f64::INFINITY));
        assert!(parse_f64("", false).is_none());
        assert!(parse_f64("1,5", false).is_none());
    }
}
