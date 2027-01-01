use pyo3::prelude::*;

const PESOS: [u32; 10] = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2];
const PREFIXOS_PERSONA: [&str; 6] = ["20", "23", "24", "27", "33", "34"];

fn partes(valor: &str) -> Option<(&str, &str, &str)> {
    let bytes = valor.as_bytes();
    if bytes.len() < 11 {
        return None;
    }
    let mut i = 0;
    for _ in 0..2 {
        if i >= bytes.len() || !bytes[i].is_ascii_digit() {
            return None;
        }
        i += 1;
    }
    let inicio = &valor[..i];
    if i < bytes.len() && bytes[i] == b'-' {
        i += 1;
    }
    let cuerpo_inicio = i;
    for _ in 0..8 {
        if i >= bytes.len() || !bytes[i].is_ascii_digit() {
            return None;
        }
        i += 1;
    }
    let cuerpo = &valor[cuerpo_inicio..i];
    if i < bytes.len() && bytes[i] == b'-' {
        i += 1;
    }
    if i + 1 != bytes.len() || !bytes[i].is_ascii_digit() {
        return None;
    }
    Some((inicio, cuerpo, &valor[i..]))
}

fn digito_verificador(inicio: &str, cuerpo: &str) -> u32 {
    let mut suma = 0;
    for (indice, byte) in inicio.bytes().chain(cuerpo.bytes()).enumerate() {
        suma += u32::from(byte - b'0') * PESOS[indice];
    }
    let resto = 11 - (suma % 11);
    if resto == 11 {
        0
    } else if resto == 10 {
        9
    } else {
        resto
    }
}

fn es_valido(valor: &str) -> bool {
    match partes(valor) {
        Some((inicio, cuerpo, fin)) => {
            u32::from(fin.as_bytes()[0] - b'0') == digito_verificador(inicio, cuerpo)
        }
        None => false,
    }
}

pub fn normalizar_cuit(valor: &str) -> String {
    identificador_normalizar_cuit(valor)
}

pub fn es_cuit_valido(valor: &str) -> bool {
    identificador_es_cuit_valido(valor)
}

#[pyfunction]
pub fn identificador_normalizar_cuit(valor: &str) -> String {
    match partes(valor) {
        Some((inicio, cuerpo, fin)) => format!("{inicio}-{cuerpo}-{fin}"),
        None => valor.to_string(),
    }
}

#[pyfunction]
pub fn identificador_es_cuit_valido(valor: &str) -> bool {
    es_valido(valor)
}

#[pyfunction]
pub fn identificador_tipo(valor: &str) -> String {
    let Some((inicio, _, _)) = partes(valor) else {
        return String::new();
    };
    if !es_valido(valor) {
        return String::new();
    }
    if PREFIXOS_PERSONA.contains(&inicio) {
        "persona".to_string()
    } else {
        "sociedad".to_string()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normaliza_digitos_y_guiones() {
        assert_eq!(
            identificador_normalizar_cuit("20123456786"),
            "20-12345678-6"
        );
        assert_eq!(
            identificador_normalizar_cuit("20-12345678-6"),
            "20-12345678-6"
        );
        assert_eq!(
            identificador_normalizar_cuit("20-123456789"),
            "20-12345678-9"
        );
        assert_eq!(
            identificador_normalizar_cuit("2012345678-9"),
            "20-12345678-9"
        );
        assert_eq!(identificador_normalizar_cuit("sin numero"), "sin numero");
    }

    #[test]
    fn valida_digito_verificador() {
        assert!(identificador_es_cuit_valido("20-12345678-6"));
        assert!(identificador_es_cuit_valido("30123456781"));
        assert!(!identificador_es_cuit_valido("20-12345678-7"));
        assert!(!identificador_es_cuit_valido("2012345678"));
        assert!(!identificador_es_cuit_valido("20-12345678-6-"));
        assert!(!identificador_es_cuit_valido("20-1234a678-6"));
        assert!(!identificador_es_cuit_valido("20-12345678-9"));
    }

    #[test]
    fn clasifica_persona_o_sociedad() {
        assert_eq!(identificador_tipo("20-12345678-6"), "persona");
        assert_eq!(identificador_tipo("30123456781"), "sociedad");
        assert_eq!(identificador_tipo("20-12345678-7"), "");
        assert_eq!(identificador_tipo(""), "");
    }
}
