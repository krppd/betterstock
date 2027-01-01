use crate::db;
use crate::errores::Error;
use crate::py_util::{campo, fila_valores, python_str_valor};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use rusqlite::OptionalExtension;
use rusqlite::types::Value;
use unicode_casefold::UnicodeCaseFold;
use unicode_normalization::UnicodeNormalization;
use unicode_normalization::char::is_combining_mark;

const PRODUCTO_COLUMNAS: [&str; 12] = [
    "codigo",
    "codigo_barras",
    "nombre",
    "categoria",
    "unidad_medida",
    "precio_costo",
    "precio_venta",
    "stock_actual",
    "stock_minimo",
    "alicuota_iva",
    "precio_oferta",
    "fecha_vencimiento",
];

const PRECIO_MAXIMO: f64 = 99_999_999.99;
const STOCK_MAXIMO: f64 = 999_999.999;

fn dict_columnas<'py>(
    py: Python<'py>,
    columnas: &[&str],
    valores: &[Value],
) -> PyResult<Bound<'py, PyDict>> {
    let diccionario = PyDict::new(py);
    for (columna, valor) in columnas.iter().zip(valores.iter()) {
        diccionario.set_item(*columna, python_str_valor(valor))?;
    }
    Ok(diccionario)
}

struct ProductoDatos {
    codigo: String,
    codigo_barras: String,
    nombre: String,
    categoria: String,
    unidad_medida: String,
    precio_costo: f64,
    precio_venta: f64,
    stock_actual: f64,
    stock_minimo: f64,
    alicuota_iva: f64,
    precio_oferta: f64,
    fecha_vencimiento: String,
}

fn extraer_producto(datos: &Bound<'_, PyDict>) -> PyResult<ProductoDatos> {
    Ok(ProductoDatos {
        codigo: campo(datos, "codigo")?.extract()?,
        codigo_barras: campo(datos, "codigo_barras")?.extract()?,
        nombre: campo(datos, "nombre")?.extract()?,
        categoria: campo(datos, "categoria")?.extract()?,
        unidad_medida: campo(datos, "unidad_medida")?.extract()?,
        precio_costo: campo(datos, "precio_costo")?.extract()?,
        precio_venta: campo(datos, "precio_venta")?.extract()?,
        stock_actual: campo(datos, "stock_actual")?.extract()?,
        stock_minimo: campo(datos, "stock_minimo")?.extract()?,
        alicuota_iva: campo(datos, "alicuota_iva")?.extract()?,
        precio_oferta: campo(datos, "precio_oferta")?.extract()?,
        fecha_vencimiento: campo(datos, "fecha_vencimiento")?.extract()?,
    })
}

fn validar_precio(valor: f64, descripcion: &str) -> Result<(), Error> {
    if !valor.is_finite() {
        return Err(Error::Valor(format!(
            "{descripcion} no es un monto válido."
        )));
    }
    if valor < 0.0 {
        return Err(Error::Valor(format!(
            "{descripcion} no puede ser negativo."
        )));
    }
    if valor > PRECIO_MAXIMO {
        return Err(Error::Valor(format!(
            "{descripcion} no puede superar $ 99.999.999,99."
        )));
    }
    Ok(())
}

fn validar_cantidad(valor: f64, descripcion: &str) -> Result<(), Error> {
    if !valor.is_finite() {
        return Err(Error::Valor(format!(
            "{descripcion} no es una cantidad válida."
        )));
    }
    if valor < 0.0 {
        return Err(Error::Valor(format!(
            "{descripcion} no puede ser negativa."
        )));
    }
    if valor > STOCK_MAXIMO {
        return Err(Error::Valor(format!(
            "{descripcion} no puede superar 999.999,999 unidades."
        )));
    }
    Ok(())
}

#[pyfunction]
pub fn validar_producto(datos: &Bound<'_, PyDict>) -> PyResult<()> {
    let producto = extraer_producto(datos)?;
    if producto.codigo.trim().is_empty() || producto.nombre.trim().is_empty() {
        return Err(
            Error::Validacion("El código y el nombre son obligatorios.".to_string())
                .a_pyerr(datos.py()),
        );
    }
    let resultado = (|| -> Result<(), Error> {
        validar_precio(producto.precio_costo, "El precio de costo")?;
        validar_precio(producto.precio_venta, "El precio de venta")?;
        validar_precio(producto.precio_oferta, "El precio de oferta")?;
        validar_cantidad(producto.stock_actual, "El stock actual")?;
        validar_cantidad(producto.stock_minimo, "El stock mínimo")?;
        if !producto.alicuota_iva.is_finite() || producto.alicuota_iva < 0.0 {
            return Err(Error::Valor(
                "La alícuota del IVA no puede ser negativa.".to_string(),
            ));
        }
        Ok(())
    })();
    resultado.map_err(|error| error.a_pyerr(datos.py()))
}

fn numero_producto(valor: &Value, defecto: f64) -> f64 {
    let texto = python_str_valor(valor);
    if texto.is_empty() {
        return defecto;
    }
    crate::decimal::parse_f64(texto.trim(), false).unwrap_or(0.0)
}

fn normalizar_busqueda(texto: &str) -> String {
    texto
        .nfkd()
        .filter(|caracter| !is_combining_mark(*caracter))
        .case_fold()
        .collect()
}

fn producto_dict<'py>(py: Python<'py>, valores: &[Value]) -> PyResult<Bound<'py, PyDict>> {
    dict_columnas(py, &PRODUCTO_COLUMNAS, valores)
}

#[pyfunction]
pub fn producto_listar(py: Python<'_>, ruta: &str) -> PyResult<Py<PyList>> {
    let filas = db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare(
                "SELECT codigo, codigo_barras, nombre, categoria, unidad_medida, \
                 precio_costo, precio_venta, stock_actual, stock_minimo, alicuota_iva, \
                 precio_oferta, fecha_vencimiento FROM productos ORDER BY rowid",
            )
            .map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map([], |fila| fila_valores(fila, 12))
            .map_err(db::error_sqlite)?;
        let mut salida = Vec::new();
        for fila in filas {
            salida.push(fila.map_err(db::error_sqlite)?);
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))?;
    let lista = PyList::empty(py);
    for valores in filas {
        lista.append(producto_dict(py, &valores)?)?;
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn producto_buscar(py: Python<'_>, ruta: &str, codigo: &str) -> PyResult<Option<Py<PyDict>>> {
    let fila = db::leer(ruta, |tx| {
        tx.query_row(
            "SELECT codigo, codigo_barras, nombre, categoria, unidad_medida, \
             precio_costo, precio_venta, stock_actual, stock_minimo, alicuota_iva, \
             precio_oferta, fecha_vencimiento FROM productos WHERE codigo = ?",
            [codigo],
            |fila| fila_valores(fila, 12),
        )
        .optional()
        .map_err(db::error_sqlite)
    })
    .map_err(|error| error.a_pyerr(py))?;
    match fila {
        Some(valores) => Ok(Some(producto_dict(py, &valores)?.unbind())),
        None => Ok(None),
    }
}

#[pyfunction]
pub fn producto_buscar_por_texto(py: Python<'_>, ruta: &str, texto: &str) -> PyResult<Py<PyList>> {
    let pares: Vec<String> = texto
        .split_whitespace()
        .map(normalizar_busqueda)
        .filter(|normal| !normal.is_empty())
        .collect();
    let filas = db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare(
                "SELECT codigo, codigo_barras, nombre, categoria, unidad_medida, \
                 precio_costo, precio_venta, stock_actual, stock_minimo, alicuota_iva, \
                 precio_oferta, fecha_vencimiento FROM productos ORDER BY rowid",
            )
            .map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map([], |fila| fila_valores(fila, 12))
            .map_err(db::error_sqlite)?;
        let mut salida = Vec::new();
        for fila in filas {
            salida.push(fila.map_err(db::error_sqlite)?);
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))?;
    let lista = PyList::empty(py);
    if pares.is_empty() {
        for valores in filas {
            lista.append(producto_dict(py, &valores)?)?;
        }
        return Ok(lista.unbind());
    }
    let mut cantidad = 0usize;
    for valores in filas {
        let codigo = normalizar_busqueda(&python_str_valor(&valores[0]));
        let barras = normalizar_busqueda(&python_str_valor(&valores[1]));
        let nombre = normalizar_busqueda(&python_str_valor(&valores[2]));
        if pares.iter().all(|normal| {
            codigo.contains(normal) || barras.contains(normal) || nombre.contains(normal)
        }) {
            lista.append(producto_dict(py, &valores)?)?;
            cantidad += 1;
            if cantidad == 50 {
                break;
            }
        }
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn productos_criticos(py: Python<'_>, ruta: &str) -> PyResult<Py<PyList>> {
    let filas = db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare(
                "SELECT codigo, codigo_barras, nombre, categoria, unidad_medida, \
                 precio_costo, precio_venta, stock_actual, stock_minimo, alicuota_iva, \
                 precio_oferta, fecha_vencimiento FROM productos ORDER BY rowid",
            )
            .map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map([], |fila| fila_valores(fila, 12))
            .map_err(db::error_sqlite)?;
        let mut salida = Vec::new();
        for fila in filas {
            salida.push(fila.map_err(db::error_sqlite)?);
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))?;
    let lista = PyList::empty(py);
    for valores in filas {
        let actual = crate::cantidades::redondear_valor(numero_producto(&valores[7], 0.0).max(0.0));
        let minimo = crate::cantidades::redondear_valor(numero_producto(&valores[8], 0.0).max(0.0));
        if actual <= minimo {
            lista.append(producto_dict(py, &valores)?)?;
        }
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn productos_stock_valorizado(py: Python<'_>, ruta: &str) -> PyResult<f64> {
    let filas = db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare("SELECT precio_costo, stock_actual FROM productos ORDER BY rowid")
            .map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map([], |fila| fila_valores(fila, 2))
            .map_err(db::error_sqlite)?;
        let mut salida = Vec::new();
        for fila in filas {
            salida.push(fila.map_err(db::error_sqlite)?);
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))?;
    let mut total = 0.0;
    for valores in filas {
        let precio = numero_producto(&valores[0], 0.0).max(0.0);
        let stock = crate::cantidades::redondear_valor(numero_producto(&valores[1], 0.0).max(0.0));
        total += precio * stock;
    }
    Ok(total)
}

#[pyfunction]
pub fn producto_guardar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<()> {
    let producto = extraer_producto(datos)?;
    db::escribir(ruta, |tx| {
        tx.execute(
            "INSERT INTO productos(codigo, codigo_barras, nombre, categoria, unidad_medida, \
             precio_costo, precio_venta, stock_actual, stock_minimo, alicuota_iva, \
             precio_oferta, fecha_vencimiento) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) \
             ON CONFLICT(codigo) DO UPDATE SET nombre=excluded.nombre, \
             codigo_barras=excluded.codigo_barras, categoria=excluded.categoria, \
             unidad_medida=excluded.unidad_medida, precio_costo=excluded.precio_costo, \
             precio_venta=excluded.precio_venta, stock_actual=excluded.stock_actual, \
             stock_minimo=excluded.stock_minimo, alicuota_iva=excluded.alicuota_iva, \
             precio_oferta=excluded.precio_oferta, \
             fecha_vencimiento=excluded.fecha_vencimiento",
            rusqlite::params![
                producto.codigo,
                producto.codigo_barras,
                producto.nombre,
                producto.categoria,
                producto.unidad_medida,
                producto.precio_costo,
                producto.precio_venta,
                producto.stock_actual,
                producto.stock_minimo,
                producto.alicuota_iva,
                producto.precio_oferta,
                producto.fecha_vencimiento,
            ],
        )
        .map_err(db::error_sqlite)?;
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn producto_eliminar(py: Python<'_>, ruta: &str, codigo: &str) -> PyResult<bool> {
    db::escribir(ruta, |tx| {
        let cambios = tx
            .execute("DELETE FROM productos WHERE codigo = ?", [codigo])
            .map_err(db::error_sqlite)?;
        Ok(cambios > 0)
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn producto_actualizar_precios(
    py: Python<'_>,
    ruta: &str,
    precios: Vec<(String, f64)>,
) -> PyResult<()> {
    if precios.is_empty() {
        return Ok(());
    }
    db::escribir(ruta, |tx| {
        for (codigo, precio) in &precios {
            tx.execute(
                "UPDATE productos SET precio_venta = ? WHERE codigo = ?",
                rusqlite::params![precio, codigo],
            )
            .map_err(db::error_sqlite)?;
        }
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn categoria_listar(py: Python<'_>, ruta: &str) -> PyResult<Vec<String>> {
    db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare("SELECT nombre FROM categorias ORDER BY rowid")
            .map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map([], |fila| fila.get::<_, Value>(0))
            .map_err(db::error_sqlite)?;
        let mut salida = Vec::new();
        for fila in filas {
            let valor = fila.map_err(db::error_sqlite)?;
            let nombre = python_str_valor(&valor);
            if !nombre.trim().is_empty() {
                salida.push(nombre);
            }
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn categoria_existe(py: Python<'_>, ruta: &str, nombre: &str) -> PyResult<bool> {
    db::leer(ruta, |tx| {
        let existe: Option<i64> = tx
            .query_row(
                "SELECT 1 FROM categorias WHERE nombre = ? COLLATE NOCASE",
                [nombre.trim()],
                |fila| fila.get(0),
            )
            .optional()
            .map_err(db::error_sqlite)?;
        Ok(existe.is_some())
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn categoria_agregar(py: Python<'_>, ruta: &str, nombre: &str) -> PyResult<String> {
    let nombre = nombre.trim().to_string();
    if nombre.is_empty() {
        return Err(
            Error::Validacion("El nombre de la categoría es obligatorio.".to_string()).a_pyerr(py),
        );
    }
    db::escribir(ruta, |tx| {
        let existe: Option<i64> = tx
            .query_row(
                "SELECT 1 FROM categorias WHERE nombre = ? COLLATE NOCASE",
                [&nombre],
                |fila| fila.get(0),
            )
            .optional()
            .map_err(db::error_sqlite)?;
        if existe.is_some() {
            return Err(Error::Validacion(format!(
                "Ya existe una categoría llamada '{nombre}'."
            )));
        }
        tx.execute("INSERT INTO categorias(nombre) VALUES (?)", [&nombre])
            .map_err(|error| match error {
                rusqlite::Error::SqliteFailure(_, _) => {
                    Error::Validacion(format!("Ya existe una categoría llamada '{nombre}'."))
                }
                otro => db::error_sqlite(otro),
            })?;
        Ok(nombre)
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn producto_validar_precio(py: Python<'_>, valor: f64, descripcion: &str) -> PyResult<f64> {
    validar_precio(valor, descripcion)
        .map(|()| valor)
        .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn producto_validar_cantidad(py: Python<'_>, valor: f64, descripcion: &str) -> PyResult<f64> {
    validar_cantidad(valor, descripcion).map_err(|error| error.a_pyerr(py))?;
    Ok(crate::cantidades::redondear_valor(valor))
}

#[pyfunction]
pub fn producto_validar_alicuota(py: Python<'_>, valor: f64) -> PyResult<f64> {
    if valor < 0.0 {
        return Err(
            Error::Valor("La alícuota del IVA no puede ser negativa.".to_string()).a_pyerr(py),
        );
    }
    Ok(valor)
}

#[pyfunction]
pub fn producto_cantidad_fila(texto: &str) -> f64 {
    let valor = crate::decimal::parse_f64(texto.trim(), false).unwrap_or(0.0);
    crate::cantidades::redondear_valor(valor).max(0.0)
}

#[pyfunction]
pub fn categoria_normalizar(py: Python<'_>, nombre: &str) -> PyResult<String> {
    let nombre = nombre.trim();
    if nombre.is_empty() {
        return Err(
            Error::Valor("El nombre de la categoría es obligatorio.".to_string()).a_pyerr(py),
        );
    }
    Ok(nombre.to_string())
}

fn valor_a_texto_opcional(valor: Option<&Bound<'_, PyAny>>) -> PyResult<String> {
    let Some(valor) = valor else {
        return Ok(String::new());
    };
    if valor.is_none() {
        return Ok(String::new());
    }
    valor.str()?.extract::<String>()
}

fn numero_de_campo(valor: Option<&Bound<'_, PyAny>>) -> f64 {
    let Some(valor) = valor else {
        return 0.0;
    };
    if valor.is_none() {
        return 0.0;
    }
    if let Ok(numero) = valor.extract::<f64>() {
        return numero;
    }
    let Ok(texto) = valor.extract::<String>() else {
        return 0.0;
    };
    crate::decimal::parse_f64(texto.trim(), false).unwrap_or(0.0)
}

#[pyfunction]
pub fn producto_desde_fila(py: Python<'_>, datos: &Bound<'_, PyDict>) -> PyResult<Py<PyDict>> {
    let codigo = valor_a_texto_opcional(datos.get_item("codigo")?.as_ref())?;
    let nombre = valor_a_texto_opcional(datos.get_item("nombre")?.as_ref())?;
    let categoria = valor_a_texto_opcional(datos.get_item("categoria")?.as_ref())?;
    let unidad_medida = valor_a_texto_opcional(datos.get_item("unidad_medida")?.as_ref())?;
    let codigo_barras = valor_a_texto_opcional(datos.get_item("codigo_barras")?.as_ref())?
        .trim()
        .to_string();
    let precio_costo = numero_de_campo(datos.get_item("precio_costo")?.as_ref()).max(0.0);
    let precio_venta = numero_de_campo(datos.get_item("precio_venta")?.as_ref()).max(0.0);
    let texto_stock = valor_a_texto_opcional(datos.get_item("stock_actual")?.as_ref())?;
    let texto_minimo = valor_a_texto_opcional(datos.get_item("stock_minimo")?.as_ref())?;
    let stock_actual = producto_cantidad_fila(&texto_stock).max(0.0);
    let stock_minimo = producto_cantidad_fila(&texto_minimo).max(0.0);
    let alicuota = match datos.get_item("alicuota_iva")? {
        None => 21.0,
        Some(valor) if valor.is_none() => 21.0,
        Some(valor) => {
            if valor
                .extract::<String>()
                .is_ok_and(|texto| texto.is_empty())
            {
                21.0
            } else {
                numero_de_campo(Some(&valor)).max(0.0)
            }
        }
    };
    let precio_oferta = match datos.get_item("precio_oferta")? {
        None => 0.0,
        Some(valor) if valor.is_none() => 0.0,
        Some(valor) => {
            if valor
                .extract::<String>()
                .is_ok_and(|texto| texto.is_empty())
            {
                0.0
            } else {
                numero_de_campo(Some(&valor)).max(0.0)
            }
        }
    };
    let fecha_texto = valor_a_texto_opcional(datos.get_item("fecha_vencimiento")?.as_ref())?;
    let fecha_vencimiento = crate::fecha::parsear_fecha_texto(&fecha_texto).unwrap_or_default();
    let mut avisos = Vec::new();
    for (descripcion, valor, maximo) in [
        ("el precio de costo", precio_costo, PRECIO_MAXIMO),
        ("el precio de venta", precio_venta, PRECIO_MAXIMO),
        ("el precio de oferta", precio_oferta, PRECIO_MAXIMO),
        ("el stock actual", stock_actual, STOCK_MAXIMO),
        ("el stock mínimo", stock_minimo, STOCK_MAXIMO),
    ] {
        if valor > maximo {
            avisos.push(format!(
                "{descripcion} del producto {codigo} supera el máximo permitido ({} > {}).",
                crate::py_util::python_str_f64(valor),
                crate::py_util::python_str_f64(maximo),
            ));
        }
    }
    let salida = PyDict::new(py);
    salida.set_item("codigo", codigo)?;
    salida.set_item("nombre", nombre)?;
    salida.set_item("categoria", categoria)?;
    salida.set_item("unidad_medida", unidad_medida)?;
    salida.set_item("codigo_barras", codigo_barras)?;
    salida.set_item("precio_costo", precio_costo)?;
    salida.set_item("precio_venta", precio_venta)?;
    salida.set_item("stock_actual", stock_actual)?;
    salida.set_item("stock_minimo", stock_minimo)?;
    salida.set_item("alicuota_iva", alicuota)?;
    salida.set_item("precio_oferta", precio_oferta)?;
    salida.set_item("fecha_vencimiento", fecha_vencimiento)?;
    salida.set_item("avisos", avisos)?;
    Ok(salida.unbind())
}
