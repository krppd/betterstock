use std::collections::HashSet;

use pyo3::prelude::*;

use crate::importador::{normalizar, parsear_precio_valor};

const MODO_CATALOGO: &str = "catalogo";
const MODO_PRECIOS: &str = "precios";
const MODO_STOCK: &str = "stock";

type SeccionNativa = (
    String,
    usize,
    usize,
    Vec<usize>,
    Vec<String>,
    Option<usize>,
    String,
);

fn normalizar_grupo(valores: Vec<String>) -> HashSet<String> {
    valores.iter().map(|valor| normalizar(valor)).collect()
}

struct AliasSecciones {
    todos: HashSet<String>,
    nombre: HashSet<String>,
    precio: HashSet<String>,
    stock: HashSet<String>,
}

impl AliasSecciones {
    fn nuevo(
        todos: Vec<String>,
        nombre: Vec<String>,
        precio: Vec<String>,
        stock: Vec<String>,
    ) -> Self {
        Self {
            todos: normalizar_grupo(todos),
            nombre: normalizar_grupo(nombre),
            precio: normalizar_grupo(precio),
            stock: normalizar_grupo(stock),
        }
    }
}

fn recortar_vacias(celdas: &[String]) -> Vec<String> {
    let mut lista: Vec<String> = celdas
        .iter()
        .map(|celda| celda.trim().to_string())
        .collect();
    while lista.last().is_some_and(String::is_empty) {
        lista.pop();
    }
    lista
}

fn es_fila_de_encabezados(fila: &[String], alias_todos: &HashSet<String>) -> bool {
    fila.iter()
        .filter(|celda| alias_todos.contains(&normalizar(celda)))
        .count()
        >= 2
}

fn es_fila_separadora(
    py: Python<'_>,
    fila: &[String],
    alias_todos: &HashSet<String>,
) -> PyResult<bool> {
    let celdas = recortar_vacias(fila);
    if celdas.is_empty() || celdas.len() > 3 {
        return Ok(false);
    }
    if celdas.len() == fila.len() {
        return Ok(false);
    }
    if es_fila_de_encabezados(fila, alias_todos) {
        return Ok(false);
    }
    for celda in celdas {
        if parsear_precio_valor(py, &celda)?.is_some() {
            return Ok(false);
        }
    }
    Ok(true)
}

fn titulo_de(fila: &[String]) -> String {
    fila.iter()
        .map(|celda| celda.trim())
        .find(|celda| !celda.is_empty())
        .unwrap_or("")
        .to_string()
}

fn tipo_sugerido(cabeceras: &[String], alias: &AliasSecciones) -> String {
    let valores: HashSet<String> = cabeceras
        .iter()
        .map(|cabecera| normalizar(cabecera))
        .collect();
    if !valores.is_disjoint(&alias.nombre) {
        return MODO_CATALOGO.to_string();
    }
    if !valores.is_disjoint(&alias.precio) {
        return MODO_PRECIOS.to_string();
    }
    if !valores.is_disjoint(&alias.stock) {
        return MODO_STOCK.to_string();
    }
    MODO_CATALOGO.to_string()
}

fn armar_seccion(
    titulo: String,
    fila_inicio: usize,
    bloque: &[usize],
    filas: &[Vec<String>],
    alias: &AliasSecciones,
) -> SeccionNativa {
    let mut fila_cabecera = None;
    let mut cabeceras = Vec::new();
    let mut datos = bloque;
    if let Some(&primero) = datos.first() {
        if es_fila_de_encabezados(&filas[primero], &alias.todos) {
            fila_cabecera = Some(primero);
            cabeceras = recortar_vacias(&filas[primero]);
            datos = &datos[1..];
        }
    }
    let fin = if let Some(&ultimo) = datos.last() {
        ultimo
    } else if let Some(cabecera) = fila_cabecera {
        cabecera
    } else {
        fila_inicio
    };
    let tipo = tipo_sugerido(&cabeceras, alias);
    (
        titulo,
        fila_inicio,
        fin,
        datos.to_vec(),
        cabeceras,
        fila_cabecera,
        tipo,
    )
}

#[pyfunction]
pub fn importador_es_fila_de_encabezados(fila: Vec<String>, alias_todos: Vec<String>) -> bool {
    let alias_todos = normalizar_grupo(alias_todos);
    es_fila_de_encabezados(&fila, &alias_todos)
}

#[pyfunction]
pub fn importador_es_fila_separadora(
    py: Python<'_>,
    fila: Vec<String>,
    alias_todos: Vec<String>,
) -> PyResult<bool> {
    let alias_todos = normalizar_grupo(alias_todos);
    es_fila_separadora(py, &fila, &alias_todos)
}

#[pyfunction]
pub fn importador_detectar_secciones(
    py: Python<'_>,
    filas: Vec<Vec<String>>,
    alias_todos: Vec<String>,
    alias_nombre: Vec<String>,
    alias_precio: Vec<String>,
    alias_stock: Vec<String>,
) -> PyResult<Vec<SeccionNativa>> {
    let alias = AliasSecciones::nuevo(alias_todos, alias_nombre, alias_precio, alias_stock);
    let Some(ancho) = filas.iter().map(Vec::len).max() else {
        return Ok(Vec::new());
    };
    let completas: Vec<Vec<String>> = filas
        .iter()
        .map(|fila| {
            let mut fila = fila.clone();
            fila.resize(ancho, String::new());
            fila
        })
        .collect();
    let mut secciones = Vec::new();
    let mut titulo = String::new();
    let mut fila_inicio = 0usize;
    let mut bloque: Vec<usize> = Vec::new();
    for (indice, fila) in completas.iter().enumerate() {
        if !fila.iter().any(|celda| !celda.trim().is_empty()) {
            continue;
        }
        if es_fila_separadora(py, fila, &alias.todos)? {
            secciones.push(armar_seccion(
                std::mem::take(&mut titulo),
                fila_inicio,
                &bloque,
                &completas,
                &alias,
            ));
            titulo = titulo_de(fila);
            fila_inicio = indice;
            bloque.clear();
            continue;
        }
        bloque.push(indice);
    }
    secciones.push(armar_seccion(
        titulo,
        fila_inicio,
        &bloque,
        &completas,
        &alias,
    ));
    Ok(secciones
        .into_iter()
        .filter(|seccion| !seccion.3.is_empty() || !seccion.4.is_empty())
        .collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn grupo(valores: &[&str]) -> HashSet<String> {
        valores.iter().map(|valor| normalizar(valor)).collect()
    }

    fn alias_prueba() -> AliasSecciones {
        AliasSecciones {
            todos: grupo(&[
                "codigo",
                "nombre",
                "descripcion",
                "precio",
                "costo",
                "cantidad",
            ]),
            nombre: grupo(&["nombre", "descripcion"]),
            precio: grupo(&["precio", "costo"]),
            stock: grupo(&["stock", "cantidad"]),
        }
    }

    #[test]
    fn recorta_celdas_vacias() {
        let fila = vec!["  titulo ".to_string(), " ".to_string(), String::new()];
        assert_eq!(recortar_vacias(&fila), vec!["titulo".to_string()]);
        assert!(recortar_vacias(&[]).is_empty());
    }

    #[test]
    fn reconoce_encabezados() {
        let alias = alias_prueba();
        let fila = vec!["Código".to_string(), "Descripción".to_string()];
        assert!(es_fila_de_encabezados(&fila, &alias.todos));
        let fila = vec!["Código".to_string(), "Otro".to_string()];
        assert!(!es_fila_de_encabezados(&fila, &alias.todos));
    }

    #[test]
    fn clasifica_tipo_de_seccion() {
        let alias = alias_prueba();
        assert_eq!(
            tipo_sugerido(&["Descripción".to_string()], &alias),
            MODO_CATALOGO
        );
        assert_eq!(tipo_sugerido(&["Costo".to_string()], &alias), MODO_PRECIOS);
        assert_eq!(tipo_sugerido(&["Cantidad".to_string()], &alias), MODO_STOCK);
        assert_eq!(tipo_sugerido(&["Otro".to_string()], &alias), MODO_CATALOGO);
    }

    #[test]
    fn arma_seccion_con_cabecera() {
        let alias = alias_prueba();
        let filas = vec![
            vec!["Codigo".to_string(), "Nombre".to_string()],
            vec!["A1".to_string(), "Gaseosa".to_string()],
        ];
        assert_eq!(
            armar_seccion("CATALOGO".to_string(), 0, &[0, 1], &filas, &alias),
            (
                "CATALOGO".to_string(),
                0,
                1,
                vec![1],
                vec!["Codigo".to_string(), "Nombre".to_string()],
                Some(0),
                MODO_CATALOGO.to_string(),
            )
        );
    }
}
