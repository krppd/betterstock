use crate::db;
use crate::errores::Error;
use crate::identificador;
use crate::py_util::{campo, f64_valor, fila_valores, python_str_valor};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use rusqlite::types::Value;
use rusqlite::{OptionalExtension, Transaction};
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

const COMERCIO_COLUMNAS: [&str; 4] = ["nombre", "direccion", "cuit", "telefono"];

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

struct ClienteDatos {
    codigo: Option<i64>,
    nombre: String,
    telefono: String,
    activo: bool,
    doc_tipo: i64,
    doc_nro: String,
    cond_iva: i64,
    email: String,
}

#[allow(clippy::too_many_arguments)]
fn normalizar_cliente(
    nombre: &str,
    telefono: &str,
    activo: bool,
    codigo: Option<i64>,
    doc_tipo: Option<i64>,
    doc_nro: Option<&str>,
    cond_iva: Option<i64>,
    email: Option<&str>,
) -> Result<ClienteDatos, Error> {
    let nombre = nombre.trim();
    if nombre.is_empty() {
        return Err(Error::Valor(
            "El nombre del cliente es obligatorio.".to_string(),
        ));
    }
    let doc_tipo = match doc_tipo {
        Some(valor) if [80, 86, 96, 99].contains(&valor) => valor,
        _ => 99,
    };
    let cond_iva = match cond_iva {
        Some(valor) if [1, 4, 5, 6].contains(&valor) => valor,
        _ => 5,
    };
    Ok(ClienteDatos {
        codigo,
        nombre: nombre.to_string(),
        telefono: telefono.trim().to_string(),
        activo,
        doc_tipo,
        doc_nro: doc_nro.unwrap_or("").trim().to_string(),
        cond_iva,
        email: email.unwrap_or("").trim().to_string(),
    })
}

fn cliente_dict<'py>(py: Python<'py>, cliente: &ClienteDatos) -> PyResult<Bound<'py, PyDict>> {
    let diccionario = PyDict::new(py);
    diccionario.set_item(
        "codigo",
        cliente
            .codigo
            .map(|valor| valor.to_string())
            .unwrap_or_default(),
    )?;
    diccionario.set_item("nombre", &cliente.nombre)?;
    diccionario.set_item("telefono", &cliente.telefono)?;
    diccionario.set_item("activo", if cliente.activo { "1" } else { "0" })?;
    diccionario.set_item("doc_tipo", cliente.doc_tipo.to_string())?;
    diccionario.set_item("doc_nro", &cliente.doc_nro)?;
    diccionario.set_item("cond_iva", cliente.cond_iva.to_string())?;
    diccionario.set_item("email", &cliente.email)?;
    Ok(diccionario)
}

fn cliente_desde_valores(valores: &[Value]) -> Option<ClienteDatos> {
    let nombre = python_str_valor(&valores[1]).trim().to_string();
    if nombre.is_empty() {
        return None;
    }
    let codigo = match &valores[0] {
        Value::Integer(valor) => Some(*valor),
        Value::Real(valor) => Some(*valor as i64),
        Value::Text(texto) => texto.parse::<i64>().ok(),
        _ => None,
    };
    let activo = match &valores[3] {
        Value::Integer(valor) => *valor != 0,
        Value::Real(valor) => *valor != 0.0,
        Value::Text(texto) => texto != "0",
        Value::Null => true,
        Value::Blob(_) => false,
    };
    let doc_tipo = f64_valor(&valores[4])
        .map(|valor| valor as i64)
        .unwrap_or(99);
    let cond_iva = f64_valor(&valores[6])
        .map(|valor| valor as i64)
        .unwrap_or(5);
    Some(ClienteDatos {
        codigo,
        nombre,
        telefono: python_str_valor(&valores[2]).trim().to_string(),
        activo,
        doc_tipo: if [80, 86, 96, 99].contains(&doc_tipo) {
            doc_tipo
        } else {
            99
        },
        doc_nro: python_str_valor(&valores[5]).trim().to_string(),
        cond_iva: if [1, 4, 5, 6].contains(&cond_iva) {
            cond_iva
        } else {
            5
        },
        email: python_str_valor(&valores[7]).trim().to_string(),
    })
}

fn clientes_desde_tx(tx: &Transaction<'_>) -> Result<Vec<ClienteDatos>, Error> {
    let mut sentencia = tx
        .prepare(
            "SELECT codigo, nombre, telefono, activo, doc_tipo, doc_nro, cond_iva, email \
             FROM clientes ORDER BY codigo",
        )
        .map_err(db::error_sqlite)?;
    let filas = sentencia
        .query_map([], |fila| fila_valores(fila, 8))
        .map_err(db::error_sqlite)?;
    let mut salida = Vec::new();
    for fila in filas {
        let valores = fila.map_err(db::error_sqlite)?;
        if let Some(cliente) = cliente_desde_valores(&valores) {
            salida.push(cliente);
        }
    }
    Ok(salida)
}

#[pyfunction]
pub fn cliente_listar(py: Python<'_>, ruta: &str) -> PyResult<Py<PyList>> {
    let clientes = db::leer(ruta, clientes_desde_tx).map_err(|error| error.a_pyerr(py))?;
    let lista = PyList::empty(py);
    for cliente in &clientes {
        lista.append(cliente_dict(py, cliente)?)?;
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn clientes_listar(py: Python<'_>, ruta: &str, solo_activos: bool) -> PyResult<Py<PyList>> {
    let mut clientes = db::leer(ruta, clientes_desde_tx).map_err(|error| error.a_pyerr(py))?;
    if solo_activos {
        clientes.retain(|cliente| cliente.activo);
    }
    clientes.sort_by_key(|cliente| cliente.nombre.case_fold().collect::<String>());
    let lista = PyList::empty(py);
    for cliente in &clientes {
        lista.append(cliente_dict(py, cliente)?)?;
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn clientes_buscar(py: Python<'_>, ruta: &str, texto: &str) -> PyResult<Py<PyList>> {
    let mut clientes = db::leer(ruta, clientes_desde_tx).map_err(|error| error.a_pyerr(py))?;
    clientes.retain(|cliente| cliente.activo);
    clientes.sort_by_key(|cliente| cliente.nombre.case_fold().collect::<String>());
    let buscado = texto.trim().case_fold().collect::<String>();
    let lista = PyList::empty(py);
    for cliente in &clientes {
        let nombre = cliente.nombre.case_fold().collect::<String>();
        let codigo = cliente
            .codigo
            .map(|valor| valor.to_string())
            .unwrap_or_default();
        if nombre.contains(&buscado) || codigo.contains(&buscado) {
            lista.append(cliente_dict(py, cliente)?)?;
        }
    }
    Ok(lista.unbind())
}

#[pyfunction]
pub fn cliente_buscar(py: Python<'_>, ruta: &str, codigo: &str) -> PyResult<Option<Py<PyDict>>> {
    let buscado = codigo.trim().to_string();
    let fila = db::leer(ruta, |tx| {
        tx.query_row(
            "SELECT codigo, nombre, telefono, activo, doc_tipo, doc_nro, cond_iva, email \
             FROM clientes WHERE codigo = ?",
            [buscado],
            |fila| fila_valores(fila, 8),
        )
        .optional()
        .map_err(db::error_sqlite)
    })
    .map_err(|error| error.a_pyerr(py))?;
    match fila.and_then(|valores| cliente_desde_valores(&valores)) {
        Some(cliente) => Ok(Some(cliente_dict(py, &cliente)?.unbind())),
        None => Ok(None),
    }
}

#[pyfunction]
pub fn cliente_existe_nombre(
    py: Python<'_>,
    ruta: &str,
    nombre: &str,
    excluir: &str,
) -> PyResult<bool> {
    db::leer(ruta, |tx| {
        let existe: Option<i64> = tx
            .query_row(
                "SELECT 1 FROM clientes WHERE nombre = ? COLLATE NOCASE AND codigo != ?",
                [nombre.trim(), excluir.trim()],
                |fila| fila.get(0),
            )
            .optional()
            .map_err(db::error_sqlite)?;
        Ok(existe.is_some())
    })
    .map_err(|error| error.a_pyerr(py))
}

fn insertar_cliente(tx: &Transaction<'_>, cliente: &ClienteDatos) -> Result<i64, Error> {
    tx.execute(
        "INSERT INTO clientes(nombre, telefono, activo, doc_tipo, doc_nro, cond_iva, email) \
         VALUES (?, ?, ?, ?, ?, ?, ?)",
        rusqlite::params![
            cliente.nombre,
            cliente.telefono,
            if cliente.activo { 1 } else { 0 },
            cliente.doc_tipo,
            cliente.doc_nro,
            cliente.cond_iva,
            cliente.email,
        ],
    )
    .map_err(db::error_sqlite)?;
    Ok(tx.last_insert_rowid())
}

fn actualizar_cliente(tx: &Transaction<'_>, cliente: &ClienteDatos) -> Result<(), Error> {
    let codigo = cliente.codigo.unwrap_or_default();
    tx.execute(
        "INSERT INTO clientes(codigo, nombre, telefono, activo, doc_tipo, doc_nro, cond_iva, email) \
         VALUES (?, ?, ?, ?, ?, ?, ?, ?) \
         ON CONFLICT(codigo) DO UPDATE SET nombre=excluded.nombre, \
         telefono=excluded.telefono, activo=excluded.activo, doc_tipo=excluded.doc_tipo, \
         doc_nro=excluded.doc_nro, cond_iva=excluded.cond_iva, email=excluded.email",
        rusqlite::params![
            codigo,
            cliente.nombre,
            cliente.telefono,
            if cliente.activo { 1 } else { 0 },
            cliente.doc_tipo,
            cliente.doc_nro,
            cliente.cond_iva,
            cliente.email,
        ],
    )
    .map_err(db::error_sqlite)?;
    Ok(())
}

#[pyfunction]
pub fn cliente_agregar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<i64> {
    let nombre: String = campo(datos, "nombre")?.extract()?;
    let telefono: String = campo(datos, "telefono")?.extract()?;
    let activo: bool = campo(datos, "activo")?.extract()?;
    let doc_tipo: Option<i64> = datos
        .get_item("doc_tipo")?
        .and_then(|valor| valor.extract().ok());
    let doc_nro: Option<String> = datos
        .get_item("doc_nro")?
        .and_then(|valor| valor.extract().ok());
    let cond_iva: Option<i64> = datos
        .get_item("cond_iva")?
        .and_then(|valor| valor.extract().ok());
    let email: Option<String> = datos
        .get_item("email")?
        .and_then(|valor| valor.extract().ok());
    let cliente = normalizar_cliente(
        &nombre,
        &telefono,
        activo,
        None,
        doc_tipo,
        doc_nro.as_deref(),
        cond_iva,
        email.as_deref(),
    )
    .map_err(|error| error.a_pyerr(py))?;
    db::escribir(ruta, |tx| insertar_cliente(tx, &cliente)).map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn cliente_actualizar(py: Python<'_>, ruta: &str, datos: &Bound<'_, PyDict>) -> PyResult<()> {
    let codigo: String = campo(datos, "codigo")?.extract()?;
    let codigo = codigo.trim().parse::<i64>().ok();
    let nombre: String = campo(datos, "nombre")?.extract()?;
    let telefono: String = campo(datos, "telefono")?.extract()?;
    let activo: bool = campo(datos, "activo")?.extract()?;
    let doc_tipo: Option<i64> = datos
        .get_item("doc_tipo")?
        .and_then(|valor| valor.extract().ok());
    let doc_nro: Option<String> = datos
        .get_item("doc_nro")?
        .and_then(|valor| valor.extract().ok());
    let cond_iva: Option<i64> = datos
        .get_item("cond_iva")?
        .and_then(|valor| valor.extract().ok());
    let email: Option<String> = datos
        .get_item("email")?
        .and_then(|valor| valor.extract().ok());
    let cliente = normalizar_cliente(
        &nombre,
        &telefono,
        activo,
        codigo,
        doc_tipo,
        doc_nro.as_deref(),
        cond_iva,
        email.as_deref(),
    )
    .map_err(|error| error.a_pyerr(py))?;
    if cliente.codigo.is_none() {
        db::escribir(ruta, |tx| {
            insertar_cliente(tx, &cliente)?;
            Ok(())
        })
        .map_err(|error| error.a_pyerr(py))
    } else {
        db::escribir(ruta, |tx| actualizar_cliente(tx, &cliente)).map_err(|error| error.a_pyerr(py))
    }
}

#[pyfunction]
pub fn cliente_guardar(
    py: Python<'_>,
    ruta: &str,
    datos: &Bound<'_, PyDict>,
) -> PyResult<Py<PyDict>> {
    let nombre: String = campo(datos, "nombre")?.extract()?;
    let telefono: String = campo(datos, "telefono")?.extract()?;
    let activo: bool = campo(datos, "activo")?.extract()?;
    let codigo: String = campo(datos, "codigo")?.extract()?;
    let doc_tipo: Option<i64> = datos.get_item("doc_tipo")?.and_then(|valor| {
        if valor.is_none() {
            None
        } else {
            valor.extract().ok()
        }
    });
    let doc_nro: Option<String> = datos.get_item("doc_nro")?.and_then(|valor| {
        if valor.is_none() {
            None
        } else {
            valor.extract().ok()
        }
    });
    let cond_iva: Option<i64> = datos.get_item("cond_iva")?.and_then(|valor| {
        if valor.is_none() {
            None
        } else {
            valor.extract().ok()
        }
    });
    let email: Option<String> = datos.get_item("email")?.and_then(|valor| {
        if valor.is_none() {
            None
        } else {
            valor.extract().ok()
        }
    });
    let codigo_texto = codigo.trim().to_string();
    let cliente = db::escribir(ruta, |tx| {
        if !nombre.trim().is_empty() {
            let excluir = codigo_texto
                .parse::<i64>()
                .map(|valor| valor.to_string())
                .unwrap_or_default();
            let existe: Option<i64> = tx
                .query_row(
                    "SELECT 1 FROM clientes WHERE nombre = ? COLLATE NOCASE AND codigo != ?",
                    [nombre.trim(), excluir.as_str()],
                    |fila| fila.get(0),
                )
                .optional()
                .map_err(db::error_sqlite)?;
            if existe.is_some() {
                return Err(Error::Validacion(format!(
                    "Ya hay un cliente llamado '{}'.",
                    nombre.trim()
                )));
            }
        }
        if !codigo_texto.is_empty() {
            let fila = tx
                .query_row(
                    "SELECT codigo, nombre, telefono, activo, doc_tipo, doc_nro, cond_iva, email \
                     FROM clientes WHERE codigo = ?",
                    [&codigo_texto],
                    |fila| fila_valores(fila, 8),
                )
                .optional()
                .map_err(db::error_sqlite)?;
            let Some(valores) = fila else {
                return Err(Error::Validacion(
                    "No se encontró el cliente indicado.".to_string(),
                ));
            };
            let anterior = cliente_desde_valores(&valores).ok_or_else(|| {
                Error::Validacion("No se encontró el cliente indicado.".to_string())
            })?;
            let actualizado = normalizar_cliente(
                &nombre,
                &telefono,
                activo,
                anterior.codigo,
                doc_tipo.or(Some(anterior.doc_tipo)),
                Some(doc_nro.as_deref().unwrap_or(&anterior.doc_nro)),
                cond_iva.or(Some(anterior.cond_iva)),
                Some(email.as_deref().unwrap_or(&anterior.email)),
            )?;
            actualizar_cliente(tx, &actualizado)?;
            Ok(actualizado)
        } else {
            let nuevo = normalizar_cliente(
                &nombre,
                &telefono,
                activo,
                None,
                doc_tipo,
                doc_nro.as_deref(),
                cond_iva,
                email.as_deref(),
            )?;
            let id = insertar_cliente(tx, &nuevo)?;
            Ok(ClienteDatos {
                codigo: Some(id),
                ..nuevo
            })
        }
    })
    .map_err(|error| error.a_pyerr(py))?;
    Ok(cliente_dict(py, &cliente)?.unbind())
}

#[pyfunction]
pub fn cliente_desactivar(py: Python<'_>, ruta: &str, codigo: &str) -> PyResult<bool> {
    db::escribir(ruta, |tx| {
        let cambios = tx
            .execute(
                "UPDATE clientes SET activo=0 WHERE codigo=?",
                [codigo.trim()],
            )
            .map_err(db::error_sqlite)?;
        Ok(cambios == 1)
    })
    .map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn comercio_guardar(
    py: Python<'_>,
    ruta: &str,
    datos: &Bound<'_, PyDict>,
) -> PyResult<Py<PyDict>> {
    let nombre: String = campo(datos, "nombre")?.extract()?;
    let direccion: String = campo(datos, "direccion")?.extract()?;
    let cuit: String = campo(datos, "cuit")?.extract()?;
    let telefono: String = campo(datos, "telefono")?.extract()?;
    let nombre = nombre.trim().to_string();
    if nombre.is_empty() {
        return Err(Error::Valor("El nombre del comercio es obligatorio.".to_string()).a_pyerr(py));
    }
    let cuit = identificador::normalizar_cuit(cuit.trim());
    if !cuit.is_empty() && !identificador::es_cuit_valido(&cuit) {
        return Err(
            Error::Valor("El CUIT no es válido: revisá los dígitos.".to_string()).a_pyerr(py),
        );
    }
    let direccion = direccion.trim().to_string();
    let telefono = telefono.trim().to_string();
    db::escribir(ruta, |tx| {
        tx.execute("DELETE FROM comercio", [])
            .map_err(db::error_sqlite)?;
        tx.execute(
            "INSERT INTO comercio(nombre, direccion, cuit, telefono) VALUES (?, ?, ?, ?)",
            rusqlite::params![&nombre, &direccion, &cuit, &telefono],
        )
        .map_err(db::error_sqlite)?;
        Ok(())
    })
    .map_err(|error| error.a_pyerr(py))?;
    let diccionario = PyDict::new(py);
    diccionario.set_item("nombre", &nombre)?;
    diccionario.set_item("direccion", &direccion)?;
    diccionario.set_item("cuit", &cuit)?;
    diccionario.set_item("telefono", &telefono)?;
    Ok(diccionario.unbind())
}

#[pyfunction]
pub fn comercio_obtener(py: Python<'_>, ruta: &str) -> PyResult<Option<Py<PyDict>>> {
    let filas = db::leer(ruta, |tx| {
        let mut sentencia = tx
            .prepare("SELECT nombre, direccion, cuit, telefono FROM comercio ORDER BY rowid")
            .map_err(db::error_sqlite)?;
        let filas = sentencia
            .query_map([], |fila| fila_valores(fila, 4))
            .map_err(db::error_sqlite)?;
        let mut salida = Vec::new();
        for fila in filas {
            salida.push(fila.map_err(db::error_sqlite)?);
        }
        Ok(salida)
    })
    .map_err(|error| error.a_pyerr(py))?;
    for valores in filas {
        let nombre = python_str_valor(&valores[0]);
        if !nombre.trim().is_empty() {
            return Ok(Some(
                dict_columnas(py, &COMERCIO_COLUMNAS, &valores)?.unbind(),
            ));
        }
    }
    Ok(None)
}

#[pyfunction]
pub fn producto_precio_vigente(precio_venta: f64, precio_oferta: f64) -> (f64, bool) {
    if precio_oferta > 0.0 {
        (precio_oferta, true)
    } else {
        (precio_venta, false)
    }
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

fn texto_opcional(datos: &Bound<'_, PyDict>, clave: &str) -> PyResult<String> {
    let Some(valor) = datos.get_item(clave)? else {
        return Ok(String::new());
    };
    if valor.is_none() {
        return Ok(String::new());
    }
    Ok(valor.str()?.extract::<String>()?.trim().to_string())
}

fn entero_cliente(valor: &Bound<'_, PyAny>, defecto: i64, estricto: bool) -> Result<i64, Error> {
    if valor.is_none() {
        return Ok(defecto);
    }
    if let Ok(numero) = valor.extract::<i64>() {
        return Ok(numero);
    }
    if let Ok(texto) = valor.extract::<String>() {
        let limpio = texto.trim();
        if limpio.is_empty() {
            return Ok(defecto);
        }
        if let Ok(numero) = limpio.parse::<i64>() {
            return Ok(numero);
        }
        if let Ok(numero) = limpio.parse::<f64>() {
            return Ok(numero as i64);
        }
        if estricto {
            return Err(Error::Valor(format!(
                "invalid literal for int() with base 10: '{texto}'"
            )));
        }
    }
    if estricto {
        return Err(Error::Valor("invalid literal for int()".to_string()));
    }
    Ok(defecto)
}

#[pyfunction]
pub fn cliente_normalizar(py: Python<'_>, datos: &Bound<'_, PyDict>) -> PyResult<Py<PyDict>> {
    let nombre = campo(datos, "nombre")?.str()?.extract::<String>()?;
    let nombre = nombre.trim().to_string();
    if nombre.is_empty() {
        return Err(Error::Valor("El nombre del cliente es obligatorio.".to_string()).a_pyerr(py));
    }
    let telefono = texto_opcional(datos, "telefono")?;
    let desde_fila = datos
        .get_item("desde_fila")?
        .and_then(|valor| valor.extract::<bool>().ok())
        .unwrap_or(false);
    let activo = match datos.get_item("activo")? {
        None => true,
        Some(valor) => {
            if desde_fila {
                if valor.is_none() {
                    true
                } else if let Ok(texto) = valor.extract::<String>() {
                    if texto.is_empty() { true } else { texto == "1" }
                } else {
                    valor.is_truthy()?
                }
            } else {
                valor.is_truthy()?
            }
        }
    };
    let codigo = match datos.get_item("codigo")? {
        None => None,
        Some(valor) if valor.is_none() => None,
        Some(valor) => {
            if let Ok(numero) = valor.extract::<i64>() {
                Some(numero)
            } else if let Ok(texto) = valor.extract::<String>() {
                texto.trim().parse::<i64>().ok()
            } else {
                None
            }
        }
    };
    let doc_tipo_valor = datos
        .get_item("doc_tipo")?
        .unwrap_or_else(|| py.None().into_bound(py));
    let doc_tipo =
        entero_cliente(&doc_tipo_valor, 99, !desde_fila).map_err(|error| error.a_pyerr(py))?;
    let doc_tipo = if [80, 86, 96, 99].contains(&doc_tipo) {
        doc_tipo
    } else {
        99
    };
    let doc_nro = texto_opcional(datos, "doc_nro")?;
    let cond_iva_valor = datos
        .get_item("cond_iva")?
        .unwrap_or_else(|| py.None().into_bound(py));
    let cond_iva =
        entero_cliente(&cond_iva_valor, 5, !desde_fila).map_err(|error| error.a_pyerr(py))?;
    let cond_iva = if [1, 4, 5, 6].contains(&cond_iva) {
        cond_iva
    } else {
        5
    };
    let email = texto_opcional(datos, "email")?;
    let salida = PyDict::new(py);
    salida.set_item("codigo", codigo)?;
    salida.set_item("nombre", &nombre)?;
    salida.set_item("telefono", &telefono)?;
    salida.set_item("activo", activo)?;
    salida.set_item("doc_tipo", doc_tipo)?;
    salida.set_item("doc_nro", &doc_nro)?;
    salida.set_item("cond_iva", cond_iva)?;
    salida.set_item("email", &email)?;
    Ok(salida.unbind())
}

#[pyfunction]
pub fn comercio_normalizar(py: Python<'_>, datos: &Bound<'_, PyDict>) -> PyResult<Py<PyDict>> {
    let nombre = campo(datos, "nombre")?.str()?.extract::<String>()?;
    let nombre = nombre.trim().to_string();
    if nombre.is_empty() {
        return Err(Error::Valor("El nombre del comercio es obligatorio.".to_string()).a_pyerr(py));
    }
    let direccion = texto_opcional(datos, "direccion")?;
    let cuit_original = texto_opcional(datos, "cuit")?;
    let cuit = identificador::normalizar_cuit(&cuit_original);
    if !cuit.is_empty() && !identificador::es_cuit_valido(&cuit) {
        return Err(
            Error::Valor("El CUIT no es válido: revisá los dígitos.".to_string()).a_pyerr(py),
        );
    }
    let telefono = texto_opcional(datos, "telefono")?;
    let salida = PyDict::new(py);
    salida.set_item("nombre", &nombre)?;
    salida.set_item("direccion", &direccion)?;
    salida.set_item("cuit", &cuit)?;
    salida.set_item("telefono", &telefono)?;
    Ok(salida.unbind())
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
