use crate::cantidades;
use crate::dinero::{Suma, redondear};
use crate::ventas::venta_subtotal;
use pyo3::prelude::*;
use std::collections::HashMap;

pub type Renglon = (String, String, f64, f64, f64);
pub type Venta = (i32, f64, Vec<Renglon>);
pub type Devolucion = (f64, Vec<(String, f64, f64)>);
pub type Producto = (String, String, f64, f64);
pub type Resumen = (usize, f64, f64, f64, f64);
type Informe = (Resumen, Vec<Producto>, HashMap<i32, f64>);

pub struct InformePublico {
    pub resumen: Resumen,
    pub ranking: Vec<Producto>,
    pub dias: HashMap<i32, f64>,
}

#[derive(Default)]
struct Productos {
    indices: HashMap<String, usize>,
    filas: Vec<Producto>,
}

impl Productos {
    fn agregar(&mut self, (codigo, nombre, cantidad, precio, descuento): Renglon) {
        let importe = venta_subtotal(precio, cantidad, descuento);
        if let Some(&i) = self.indices.get(&codigo) {
            self.filas[i].2 += cantidad;
            self.filas[i].3 += importe;
        } else {
            self.indices.insert(codigo.clone(), self.filas.len());
            self.filas.push((codigo, nombre, cantidad, importe));
        }
    }

    fn ordenar(mut self) -> Vec<Producto> {
        self.filas.sort_by(|a, b| b.2.total_cmp(&a.2));
        self.filas
    }
}

pub fn calcular(
    ventas: Vec<Venta>,
    devoluciones: Vec<Devolucion>,
    devuelto_por_dia: Vec<(i32, f64)>,
) -> Informe {
    let cantidad = ventas.len();
    let (mut unidades, mut total, mut devuelto) = (0.0, 0.0, 0.0);
    let mut productos = Productos::default();
    let mut dias = HashMap::new();
    for (dia, cobrado, detalle) in ventas {
        total += cobrado;
        *dias.entry(dia).or_insert(0.0) += cobrado;
        let mut suma = Suma::default();
        for renglon in detalle {
            suma.agregar(renglon.2);
            productos.agregar(renglon);
        }
        unidades += cantidades::redondear_valor(suma.total());
    }
    for (importe, items) in devoluciones {
        total = redondear(total - importe, 2).max(0.0);
        devuelto += importe;
        for (codigo, cantidad, subtotal) in items {
            unidades = cantidades::redondear_valor(unidades - cantidad).max(0.0);
            if let Some(&i) = productos.indices.get(&codigo) {
                let fila = &mut productos.filas[i];
                fila.2 = cantidades::redondear_valor(fila.2 - cantidad).max(0.0);
                fila.3 = redondear(fila.3 - subtotal, 2).max(0.0);
            }
        }
    }
    for (dia, importe) in devuelto_por_dia {
        let neto = dias.entry(dia).or_insert(0.0);
        *neto = redondear(*neto - importe, 2).max(0.0);
    }
    let promedio = if cantidad > 0 {
        total / cantidad as f64
    } else {
        0.0
    };
    let resumen = (cantidad, unidades, total, promedio, devuelto);
    (resumen, productos.ordenar(), dias)
}

#[pyfunction]
pub fn estadisticas_calcular(
    ventas: Vec<Venta>,
    devoluciones: Vec<Devolucion>,
    devuelto_por_dia: Vec<(i32, f64)>,
) -> Informe {
    calcular(ventas, devoluciones, devuelto_por_dia)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ranking_conserva_nombre_y_orden_de_aparicion() {
        let mut productos = Productos::default();
        productos.agregar(("Z".into(), "Viejo".into(), 0.5, 10.0, 10.0));
        productos.agregar(("A".into(), "Otro".into(), 1.0, 8.0, 0.0));
        productos.agregar(("Z".into(), "Nuevo".into(), 0.5, 20.0, 0.0));
        assert_eq!(
            productos.ordenar()[0],
            ("Z".into(), "Viejo".into(), 1.0, 14.5)
        );
    }
}
