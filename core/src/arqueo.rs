use crate::dinero::{Suma, centavos_validos, importe_fuera_de_rango};
use crate::errores::Error;
use pyo3::prelude::*;
use std::collections::HashMap;

type Movimiento = (String, f64, String, String);
type Devolucion = (f64, String, Vec<f64>);
type ResultadoArqueo = (HashMap<String, i128>, i128, f64, f64, f64);

fn movimientos_caja(movimientos: Vec<Movimiento>, con_fondo: bool) -> (f64, f64) {
    let (mut egresos, mut ingresos) = (Suma::default(), Suma::default());
    for (tipo, importe, categoria, concepto) in movimientos {
        match tipo.as_str() {
            "egreso" => egresos.agregar(importe),
            "ingreso" if con_fondo && (categoria == "apertura" || concepto.contains("fondo")) => {}
            "ingreso" => ingresos.agregar(importe),
            _ => {}
        }
    }
    (egresos.total(), ingresos.total())
}

fn devoluciones(reintegros: Vec<Devolucion>) -> (f64, f64) {
    let (mut total, mut efectivo) = (Suma::default(), Suma::default());
    for (importe, medio, pagos) in reintegros {
        total.agregar(importe);
        efectivo.agregar(match medio.as_str() {
            "efectivo" => importe,
            "mixto" => importe.min(pagos.into_iter().sum::<Suma>().total()),
            _ => 0.0,
        });
    }
    (total.total(), efectivo.total())
}

pub fn calcular(
    pagos: Vec<(String, f64)>,
    movimientos: Vec<Movimiento>,
    reintegros: Vec<Devolucion>,
    con_fondo: bool,
) -> Result<ResultadoArqueo, Error> {
    let mut medios = HashMap::new();
    for (medio, importe) in pagos {
        let saldo = medios.entry(medio).or_insert(0i128);
        *saldo = saldo
            .checked_add(centavos_validos(importe).ok_or_else(importe_fuera_de_rango)?)
            .ok_or_else(importe_fuera_de_rango)?;
    }
    let efectivo = medios.get("efectivo").copied().unwrap_or(0);
    let (egresos, ingresos) = movimientos_caja(movimientos, con_fondo);
    let (total, devuelto) = devoluciones(reintegros);
    centavos_validos(total).ok_or_else(importe_fuera_de_rango)?;
    for (importe, signo) in [(egresos, -1), (ingresos, 1), (devuelto, -1)] {
        let cents = centavos_validos(importe).ok_or_else(importe_fuera_de_rango)?;
        if importe > 0.0 {
            let saldo = medios.entry("efectivo".into()).or_insert(0);
            *saldo = saldo
                .checked_add(signo * cents)
                .ok_or_else(importe_fuera_de_rango)?;
        }
    }
    Ok((medios, efectivo, egresos, ingresos, total))
}

#[pyfunction]
pub fn arqueo_calcular(
    py: Python<'_>,
    pagos: Vec<(String, f64)>,
    movimientos: Vec<Movimiento>,
    reintegros: Vec<Devolucion>,
    con_fondo: bool,
) -> PyResult<ResultadoArqueo> {
    calcular(pagos, movimientos, reintegros, con_fondo).map_err(|error| error.a_pyerr(py))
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

    #[test]
    fn redondea_importes_por_medio() {
        let pagos = vec![
            ("efectivo".to_string(), 5.05),
            ("credito".to_string(), 10.0),
            ("fiado".to_string(), 14.95),
        ];
        let caja = vec![
            (
                "ingreso".into(),
                100.0,
                "apertura".into(),
                "Apertura".into(),
            ),
            ("ingreso".into(), 0.10, "".into(), "Otro".into()),
            ("egreso".into(), 0.05, "".into(), "Compra".into()),
        ];
        let reintegros = vec![(20.0, "mixto".into(), vec![1.0, 2.05])];
        let (medios, efectivo, egresos, ingresos, total) =
            calcular(pagos, caja, reintegros, true).unwrap();
        assert_eq!(efectivo, 505);
        assert_eq!(medios.get("credito"), Some(&1000));
        assert_eq!(medios.get("efectivo"), Some(&205));
        assert_eq!((egresos, ingresos, total), (0.05, 0.10, 20.0));
    }
}
