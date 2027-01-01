use pyo3::prelude::*;

pub fn parse_iso(texto: &str) -> Option<(i32, u32, u32)> {
    let bytes = texto.as_bytes();
    if bytes.len() != 10 || bytes[4] != b'-' || bytes[7] != b'-' {
        return None;
    }
    if !bytes[..4].iter().all(u8::is_ascii_digit)
        || !bytes[5..7].iter().all(u8::is_ascii_digit)
        || !bytes[8..].iter().all(u8::is_ascii_digit)
    {
        return None;
    }
    let anio = texto[..4].parse::<i32>().ok()?;
    let mes = texto[5..7].parse::<u32>().ok()?;
    let dia = texto[8..].parse::<u32>().ok()?;
    if anio < 1 || !(1..=12).contains(&mes) {
        return None;
    }
    let bisiesto = (anio % 4 == 0 && anio % 100 != 0) || anio % 400 == 0;
    let dias_mes = match mes {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if bisiesto => 29,
        2 => 28,
        _ => return None,
    };
    if dia == 0 || dia > dias_mes {
        return None;
    }
    Some((anio, mes, dia))
}

pub fn ordinal_iso(texto: &str) -> Option<i32> {
    let (anio, mes, dia) = parse_iso(texto)?;
    Some(ordinal(anio, mes, dia))
}

pub fn ordinal(anio: i32, mes: u32, dia: u32) -> i32 {
    let anterior = anio - 1;
    let mut dias = 365 * anterior + anterior / 4 - anterior / 100 + anterior / 400;
    let bisiesto = (anio % 4 == 0 && anio % 100 != 0) || anio % 400 == 0;
    let acumulados = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
    dias += acumulados[(mes - 1) as usize];
    if mes > 2 && bisiesto {
        dias += 1;
    }
    dias + dia as i32
}

pub fn formatear_dmy_iso(texto: &str) -> Option<String> {
    let (anio, mes, dia) = parse_iso(texto)?;
    Some(format!("{dia:02}/{mes:02}/{anio:04}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ordinal_coincide_con_python() {
        assert_eq!(ordinal_iso("0001-01-01"), Some(1));
        assert_eq!(ordinal_iso("2024-02-28"), Some(738944));
        assert_eq!(ordinal_iso("2024-02-29"), Some(738945));
        assert_eq!(ordinal_iso("2024-03-01"), Some(738946));
        assert!(parse_iso("2023-02-29").is_none());
    }
}

fn parse_componentes(texto: &str, separador: char) -> Option<Vec<&str>> {
    let partes: Vec<&str> = texto.split(separador).collect();
    if partes.len() != 3 || partes.iter().any(|parte| parte.is_empty()) {
        return None;
    }
    if !partes
        .iter()
        .all(|parte| parte.chars().all(|c| c.is_ascii_digit()))
    {
        return None;
    }
    Some(partes)
}

fn validar_fecha(anio: i32, mes: u32, dia: u32) -> Option<String> {
    if !(1..=9999).contains(&anio) || !(1..=12).contains(&mes) {
        return None;
    }
    let bisiesto = (anio % 4 == 0 && anio % 100 != 0) || anio % 400 == 0;
    let dias_mes = match mes {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if bisiesto => 29,
        2 => 28,
        _ => return None,
    };
    if dia == 0 || dia > dias_mes {
        return None;
    }
    Some(format!("{anio:04}-{mes:02}-{dia:02}"))
}

pub fn parsear_fecha_texto(texto: &str) -> Option<String> {
    let texto = texto.trim();
    if texto.is_empty() {
        return None;
    }
    if let Some(partes) = parse_componentes(texto, '-') {
        if partes[0].len() == 4 {
            let anio = partes[0].parse().ok()?;
            let mes = partes[1].parse().ok()?;
            let dia = partes[2].parse().ok()?;
            return validar_fecha(anio, mes, dia);
        }
        if partes[2].len() == 4 {
            let dia = partes[0].parse().ok()?;
            let mes = partes[1].parse().ok()?;
            let anio = partes[2].parse().ok()?;
            return validar_fecha(anio, mes, dia);
        }
    }
    if let Some(partes) = parse_componentes(texto, '/') {
        let dia = partes[0].parse().ok()?;
        let mes = partes[1].parse().ok()?;
        let anio = if partes[2].len() <= 2 {
            let valor: i32 = partes[2].parse().ok()?;
            if valor >= 69 {
                1900 + valor
            } else {
                2000 + valor
            }
        } else {
            partes[2].parse().ok()?
        };
        return validar_fecha(anio, mes, dia);
    }
    None
}

#[pyfunction]
pub fn fecha_parsear(texto: &str) -> Option<String> {
    parsear_fecha_texto(texto)
}

fn dias_del_mes(anio: i32, mes: u32) -> u32 {
    let bisiesto = (anio % 4 == 0 && anio % 100 != 0) || anio % 400 == 0;
    match mes {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if bisiesto => 29,
        2 => 28,
        _ => 0,
    }
}

fn desde_ordinal(ordinal: i32) -> Option<(i32, u32, u32)> {
    let z = ordinal.checked_sub(719163)? + 719468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let mut anio = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let dia = doy - (153 * mp + 2) / 5 + 1;
    let mes = mp + if mp < 10 { 3 } else { -9 };
    if mes <= 2 {
        anio += 1;
    }
    if !(1..=9999).contains(&anio) || !(1..=12).contains(&mes) || !(1..=31).contains(&dia) {
        return None;
    }
    Some((anio, mes as u32, dia as u32))
}

#[pyfunction]
pub fn fecha_rango_mes(anio: i32, mes: u32) -> Option<(String, String)> {
    if !(1..=9999).contains(&anio) || !(1..=12).contains(&mes) {
        return None;
    }
    Some((
        format!("{anio:04}-{mes:02}-01"),
        format!("{anio:04}-{mes:02}-{:02}", dias_del_mes(anio, mes)),
    ))
}

#[pyfunction]
pub fn fecha_restar_dias(fecha_iso: &str, dias: i64) -> Option<String> {
    let ordinal = ordinal_iso(fecha_iso)? as i64 - dias;
    let ordinal = i32::try_from(ordinal).ok()?;
    let (anio, mes, dia) = desde_ordinal(ordinal)?;
    Some(format!("{anio:04}-{mes:02}-{dia:02}"))
}

#[pyfunction]
pub fn fecha_periodo_anterior(desde_iso: &str, hasta_iso: &str) -> Option<(String, String)> {
    let desde = ordinal_iso(desde_iso)?;
    let hasta = ordinal_iso(hasta_iso)?;
    let dias = i64::from(hasta - desde) + 1;
    let inicio = i64::from(desde) - dias;
    let fin = i64::from(desde) - 1;
    let convertir = |ordinal: i64| -> Option<String> {
        let ordinal = i32::try_from(ordinal).ok()?;
        let (anio, mes, dia) = desde_ordinal(ordinal)?;
        Some(format!("{anio:04}-{mes:02}-{dia:02}"))
    };
    Some((convertir(inicio)?, convertir(fin)?))
}

#[cfg(test)]
mod pruebas_fechas {
    use super::*;

    #[test]
    fn rangos_y_restas_coinciden() {
        assert_eq!(
            fecha_rango_mes(2024, 2),
            Some(("2024-02-01".to_string(), "2024-02-29".to_string()))
        );
        assert_eq!(
            fecha_restar_dias("2026-01-01", 1),
            Some("2025-12-31".to_string())
        );
        assert_eq!(fecha_restar_dias("0001-01-01", 1), None);
        assert_eq!(
            fecha_periodo_anterior("2026-03-01", "2026-03-31"),
            Some(("2026-01-29".to_string(), "2026-02-28".to_string()))
        );
    }
}
