use crate::decimal;
use crate::errores::Error;

pub fn redondear(n: f64, decimales: u8) -> f64 {
    if !n.is_finite() {
        return n;
    }
    format!("{:.*}", usize::from(decimales), n)
        .parse::<f64>()
        .unwrap_or(n)
}

pub fn centavos_validos(n: f64) -> Option<i128> {
    decimal::parse_finito(&n.to_string(), false)?.a_i128_escalado(2)
}

pub fn importe_fuera_de_rango() -> Error {
    Error::Validacion("El importe total está fuera del rango permitido.".to_string())
}

pub fn centavos(n: f64) -> i128 {
    if !n.is_finite() {
        return 0;
    }
    match centavos_validos(n) {
        Some(valor) => valor,
        None => {
            if n.is_sign_negative() {
                i128::MIN
            } else {
                i128::MAX
            }
        }
    }
}

pub fn desde_centavos(valor: i128) -> f64 {
    valor as f64 / 100.0
}

#[derive(Default)]
pub struct Suma {
    valor: f64,
    error: f64,
}

impl Suma {
    pub fn agregar(&mut self, n: f64) {
        let nuevo = self.valor + n;
        self.error += if self.valor.abs() >= n.abs() {
            (self.valor - nuevo) + n
        } else {
            (n - nuevo) + self.valor
        };
        self.valor = nuevo;
    }

    pub fn total(&self) -> f64 {
        if self.error != 0.0 && self.error.is_finite() {
            self.valor + self.error
        } else {
            self.valor
        }
    }
}

impl std::iter::Sum<f64> for Suma {
    fn sum<I: Iterator<Item = f64>>(valores: I) -> Self {
        let mut suma = Self::default();
        for n in valores {
            suma.agregar(n);
        }
        suma
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn compensa_residuos() {
        let suma: Suma = [1e18, 0.01, -1e18].into_iter().sum();
        assert_eq!(suma.total(), 0.01);
        assert_eq!(std::iter::repeat_n(0.1, 10).sum::<Suma>().total(), 1.0);
    }

    #[test]
    fn redondeo_equivale_a_round() {
        for (valor, esperado) in [
            (0.005, 0.01),
            (1.005, 1.0),
            (2.675, 2.67),
            (2.685, 2.69),
            (0.125, 0.12),
            (0.375, 0.38),
            (-1.005, -1.0),
        ] {
            assert_eq!(redondear(valor, 2), esperado, "{valor}");
        }
    }

    #[test]
    fn centavos_redondean_medio_centavo_hacia_arriba() {
        assert_eq!(centavos(0.005), 1);
        assert_eq!(centavos(1.005), 101);
        assert_eq!(centavos(2.675), 268);
        assert_eq!(centavos(-1.005), -101);
        assert_eq!(centavos(499_999_999_950.99), 49_999_999_995_099);
        assert_eq!(centavos(1e18), 100_000_000_000_000_000_000);
        assert_eq!(centavos(f64::NAN), 0);
    }
}
