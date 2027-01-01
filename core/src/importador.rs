use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use unicode_casefold::UnicodeCaseFold;
use unicode_normalization::UnicodeNormalization;
use unicode_normalization::char::is_combining_mark;

const DELIMITADORES: [char; 4] = [',', ';', '\t', '|'];

pub fn normalizar(texto: &str) -> String {
    let mut salida = String::with_capacity(texto.len());
    for caracter in texto
        .nfkd()
        .filter(|caracter| !is_combining_mark(*caracter))
        .case_fold()
    {
        if caracter.is_alphanumeric() {
            salida.push(caracter);
        }
    }
    salida
}

#[pyfunction]
pub fn importador_normalizar(texto: &str) -> String {
    normalizar(texto)
}

fn separador_unico(texto: &str, separador: char) -> String {
    if texto.matches(separador).count() > 1 {
        return texto.replace(separador, "");
    }
    let (entero, decimales) = texto.split_once(separador).unwrap_or((texto, ""));
    if decimales.chars().count() == 3 && !entero.is_empty() {
        format!("{entero}{decimales}")
    } else {
        format!("{entero}.{decimales}")
    }
}

fn parsear_float(py: Python<'_>, texto: &str) -> PyResult<Option<f64>> {
    if let Ok(valor) = texto.parse::<f64>() {
        return Ok(Some(valor));
    }
    let permitido = texto.bytes().all(|byte| {
        !byte.is_ascii()
            || byte.is_ascii_digit()
            || matches!(byte, b'.' | b'+' | b'-' | b'e' | b'E' | b'_')
    });
    if !permitido {
        return Ok(None);
    }
    match py.import("builtins")?.getattr("float")?.call1((texto,)) {
        Ok(valor) => valor.extract::<f64>().map(Some),
        Err(error) if error.is_instance_of::<PyValueError>(py) => Ok(None),
        Err(error) => Err(error),
    }
}

pub fn parsear_precio_valor(py: Python<'_>, limpio: &str) -> PyResult<Option<f64>> {
    if limpio.is_empty() {
        return Ok(None);
    }
    let mut limpio = limpio.replace(['$', '€', '\u{a0}', ' ', '\t'], "");
    if let Some(resto) = limpio.strip_suffix('%') {
        limpio = resto.to_string();
    }
    let negativo = limpio.starts_with('-');
    if negativo || limpio.starts_with('+') {
        limpio = limpio[1..].to_string();
    }
    if limpio.contains(',') && limpio.contains('.') {
        if limpio.rfind(',') > limpio.rfind('.') {
            limpio = limpio.replace('.', "").replace(',', ".");
        } else {
            limpio = limpio.replace(',', "");
        }
    } else if limpio.contains(',') {
        limpio = separador_unico(&limpio, ',');
    } else if limpio.contains('.') {
        limpio = separador_unico(&limpio, '.');
    }
    let Some(valor) = parsear_float(py, &limpio)? else {
        return Ok(None);
    };
    if !valor.is_finite() {
        return Ok(None);
    }
    Ok(Some(if negativo { -valor } else { valor }))
}

#[pyfunction]
pub fn importador_parsear_precio(py: Python<'_>, limpio: &str) -> PyResult<Option<f64>> {
    parsear_precio_valor(py, limpio)
}

fn contar_campos(linea: &str, delimitador: char) -> usize {
    let mut campos = 1usize;
    let mut en_comillas = false;
    let mut inicio_campo = true;
    let mut caracteres = linea.chars().peekable();
    while let Some(caracter) = caracteres.next() {
        if en_comillas {
            if caracter == '"' {
                if caracteres.peek() == Some(&'"') {
                    caracteres.next();
                } else {
                    en_comillas = false;
                }
            }
        } else if inicio_campo && caracter == '"' {
            en_comillas = true;
            inicio_campo = false;
        } else if caracter == delimitador {
            campos += 1;
            inicio_campo = true;
        } else {
            inicio_campo = false;
        }
    }
    campos
}

#[pyfunction]
pub fn importador_delimitadores_conteos(lineas: Vec<String>) -> Vec<Vec<usize>> {
    DELIMITADORES
        .iter()
        .map(|&delimitador| {
            let mut conteos = Vec::new();
            for linea in &lineas {
                let campos = contar_campos(linea, delimitador);
                if campos > 1 {
                    conteos.push(campos);
                }
            }
            conteos
        })
        .collect()
}

pub fn coincidir(cabeceras: &[String], alias: &[(String, Vec<String>)]) -> Vec<(String, usize)> {
    let normalizados: Vec<String> = cabeceras
        .iter()
        .map(|cabecera| normalizar(cabecera))
        .collect();
    let alias_normalizados: Vec<(&str, Vec<String>)> = alias
        .iter()
        .map(|(campo, alias_campo)| {
            (
                campo.as_str(),
                alias_campo
                    .iter()
                    .map(|a| normalizar(a))
                    .collect::<Vec<_>>(),
            )
        })
        .collect();
    let mut usados = vec![false; normalizados.len()];
    let mut resultado: Vec<(String, usize)> = Vec::new();

    for (campo, alias_campo) in &alias_normalizados {
        for (indice, valor) in normalizados.iter().enumerate() {
            if usados[indice] || valor.is_empty() {
                continue;
            }
            if alias_campo.iter().any(|a| a == valor) {
                resultado.push(((*campo).to_string(), indice));
                usados[indice] = true;
                break;
            }
        }
    }

    let mut candidatos: Vec<(usize, usize, usize, String)> = Vec::new();
    for (indice_campo, (campo, alias_campo)) in alias_normalizados.iter().enumerate() {
        for (indice, valor) in normalizados.iter().enumerate() {
            if usados[indice] || valor.is_empty() {
                continue;
            }
            for a in alias_campo {
                if a.chars().count() < 3 || valor.chars().count() < 3 {
                    continue;
                }
                if valor.contains(a) || a.contains(valor) {
                    candidatos.push((
                        a.chars().count(),
                        indice_campo,
                        indice,
                        (*campo).to_string(),
                    ));
                    break;
                }
            }
        }
    }

    candidatos.sort_by(|a, b| b.0.cmp(&a.0).then(a.1.cmp(&b.1)).then(a.2.cmp(&b.2)));
    for (_, _, indice, campo) in candidatos {
        if resultado.iter().any(|(existente, _)| existente == &campo) || usados[indice] {
            continue;
        }
        resultado.push((campo, indice));
        usados[indice] = true;
    }
    resultado
}

#[pyfunction]
pub fn importador_coincidir_columnas(
    cabeceras: Vec<String>,
    alias: Vec<(String, Vec<String>)>,
) -> Vec<(String, usize)> {
    coincidir(&cabeceras, &alias)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normaliza_texto() {
        assert_eq!(normalizar("Código de Barras"), "codigodebarras");
        assert_eq!(normalizar("PRECIO-VENTA (€)"), "precioventa");
        assert_eq!(normalizar("Straße"), "strasse");
        assert_eq!(normalizar("Ñandú"), "nandu");
    }

    #[test]
    fn cuenta_campos_con_comillas() {
        assert_eq!(contar_campos("a,b,c", ','), 3);
        assert_eq!(contar_campos("\"a,b\",c", ','), 2);
        assert_eq!(contar_campos("\"a\"\"b\",c", ','), 2);
        assert_eq!(contar_campos("\"a", ','), 1);
        assert_eq!(contar_campos("a\0b,c", ','), 2);
    }

    #[test]
    fn coincide_columnas_con_alias() {
        let alias = vec![
            (
                "codigo".to_string(),
                vec![
                    "Código de barras".to_string(),
                    "codigo".to_string(),
                    "cod".to_string(),
                ],
            ),
            (
                "nombre".to_string(),
                vec!["nombre".to_string(), "descripcion".to_string()],
            ),
            (
                "precio_venta".to_string(),
                vec!["Precio de venta".to_string(), "precio".to_string()],
            ),
        ];
        let cabeceras = vec![
            "Precio".to_string(),
            "Código de barras".to_string(),
            "Descripción".to_string(),
        ];
        assert_eq!(
            coincidir(&cabeceras, &alias),
            vec![
                ("codigo".to_string(), 1),
                ("nombre".to_string(), 2),
                ("precio_venta".to_string(), 0),
            ]
        );
    }
}
