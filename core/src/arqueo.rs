use crate::dinero::{Suma, centavos};
use pyo3::prelude::*;
use std::collections::HashMap;

type Movimiento = (String, f64, String, String);
type Devolucion = (f64, String, Vec<f64>);
type Arqueo = (HashMap<String, i128>, i128, f64, f64, f64);

fn movimientos_caja(movimientos: Vec<Movimiento>, con_fondo: bool) -> (f64, f64) {
    let (mut egresos, mut ingresos) = (0.0, 0.0);
    for (tipo, importe, categoria, concepto) in movimientos {
        match tipo.as_str() {
            "egreso" => egresos += importe,
            "ingreso" if con_fondo && (categoria == "apertura" || concepto.contains("fondo")) => {}
            "ingreso" => ingresos += importe,
            _ => {}
        }
    }
    (egresos, ingresos)
}

fn devoluciones(reintegros: Vec<Devolucion>) -> (f64, f64) {
    let (mut total, mut efectivo) = (0.0, 0.0);
    for (importe, medio, pagos) in reintegros {
        total += importe;
        efectivo += match medio.as_str() {
            "efectivo" => importe,
            "mixto" => importe.min(pagos.into_iter().sum::<Suma>().total()),
            _ => 0.0,
        };
    }
    (total, efectivo)
}

#[pyfunction]
pub fn arqueo_calcular(
    py: Python<'_>,
    pagos: Vec<(String, f64)>,
    movimientos: Vec<Movimiento>,
    reintegros: Vec<Devolucion>,
    con_fondo: bool,
) -> PyResult<Arqueo> {
    let mut medios = HashMap::new();
    for (medio, importe) in pagos {
        *medios.entry(medio).or_insert(0) += centavos(py, importe)?;
    }
    let efectivo = medios.get("efectivo").copied().unwrap_or(0);
    let (egresos, ingresos) = movimientos_caja(movimientos, con_fondo);
    let (total, devuelto) = devoluciones(reintegros);
    for (importe, signo) in [(egresos, -1), (ingresos, 1), (devuelto, -1)] {
        if importe > 0.0 {
            *medios.entry("efectivo".into()).or_insert(0) += signo * centavos(py, importe)?;
        }
    }
    Ok((medios, efectivo, egresos, ingresos, total))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fondo_de_turno_no_se_duplica() {
        let caja = vec![
            ("ingreso".into(), 100.0, "apertura".into(), "".into()),
            ("ingreso".into(), 20.0, "".into(), "fondo inicial".into()),
            ("ingreso".into(), 30.0, "".into(), "otros".into()),
            ("egreso".into(), 15.0, "".into(), "otros".into()),
        ];
        assert_eq!(movimientos_caja(caja.clone(), true), (15.0, 30.0));
        assert_eq!(movimientos_caja(caja, false), (15.0, 150.0));
    }

    #[test]
    fn caja_resta_solo_la_parte_pagada_en_efectivo() {
        let reintegros = vec![
            (100.0, "mixto".into(), vec![5.0, 25.0]),
            (10.0, "mixto".into(), vec![20.0]),
            (40.0, "efectivo".into(), vec![]),
            (50.0, "credito".into(), vec![]),
        ];
        assert_eq!(devoluciones(reintegros), (200.0, 80.0));
    }
}
