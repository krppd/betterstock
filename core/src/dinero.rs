use pyo3::prelude::*;

pub fn redondear(py: Python<'_>, n: f64, decimales: u8) -> PyResult<f64> {
    n.into_pyobject(py)?
        .call_method1("__round__", (decimales,))?
        .extract()
}

pub fn centavos(py: Python<'_>, n: f64) -> PyResult<i128> {
    if !n.is_finite() {
        return Ok(0);
    }
    let escalado = n * 100.0;
    if n.abs() < 1e12 && (escalado.fract().abs() - 0.5).abs() > 0.05 {
        return Ok(escalado.round() as i128);
    }
    let decimal = py.import("decimal")?.getattr("Decimal")?;
    let texto = n.into_pyobject(py)?.str()?;
    decimal
        .call1((texto,))?
        .call_method1("quantize", (decimal.call1(("0.01",))?, "ROUND_HALF_UP"))?
        .call_method1("scaleb", (2,))?
        .call_method0("__int__")?
        .extract()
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
}
