from __future__ import annotations

import sqlite3

from repositories.sqlite import VERSION_ESQUEMA, conectar

COLUMNAS_PRODUCTOS = (
    "codigo", "codigo_barras", "nombre", "categoria", "unidad_medida", "precio_costo",
    "precio_venta", "stock_actual", "stock_minimo", "alicuota_iva",
    "precio_oferta", "promo_cantidad", "promo_precio", "fecha_vencimiento",
    "identidad_lotes",
)

COLUMNAS_USUARIOS = ("usuario", "password_hash", "permiso", "permisos_extra")


def columnas(ruta, tabla: str) -> list[str]:
    conexion = sqlite3.connect(str(ruta))
    try:
        return [fila[1] for fila in conexion.execute(f"PRAGMA table_info({tabla})")]
    finally:
        conexion.close()


def test_una_base_nueva_nace_con_las_columnas_del_plan_pagado(tmp_path) -> None:
    ruta = tmp_path / "betterstock.db"
    conexion = conectar(ruta)
    conexion.close()
    assert columnas(ruta, "productos") == list(COLUMNAS_PRODUCTOS)
    assert columnas(ruta, "usuarios") == list(COLUMNAS_USUARIOS)


def test_una_base_vieja_recibe_las_columnas_que_faltan(tmp_path) -> None:
    ruta = tmp_path / "betterstock.db"
    conexion = sqlite3.connect(str(ruta))
    conexion.executescript(
        "CREATE TABLE productos(codigo TEXT PRIMARY KEY, nombre TEXT NOT NULL,"
        " categoria TEXT DEFAULT '', unidad_medida TEXT DEFAULT '',"
        " precio_costo REAL DEFAULT 0, precio_venta REAL DEFAULT 0,"
        " stock_actual INTEGER DEFAULT 0, stock_minimo INTEGER DEFAULT 0,"
        " alicuota_iva REAL DEFAULT 21.0, precio_oferta REAL DEFAULT 0,"
        " fecha_vencimiento TEXT DEFAULT '');"
        "CREATE TABLE usuarios(usuario TEXT PRIMARY KEY, password_hash TEXT NOT NULL,"
        " permiso TEXT DEFAULT 'vendedor');"
    )
    conexion.commit()
    conexion.close()

    conexion = conectar(ruta)
    conexion.close()

    assert sorted(columnas(ruta, "productos")) == sorted(COLUMNAS_PRODUCTOS)
    assert sorted(columnas(ruta, "usuarios")) == sorted(COLUMNAS_USUARIOS)


def test_una_base_sin_la_tabla_de_usuarios_tambien_las_crea(tmp_path) -> None:
    ruta = tmp_path / "betterstock.db"
    conexion = sqlite3.connect(str(ruta))
    conexion.execute("CREATE TABLE productos(codigo TEXT PRIMARY KEY, nombre TEXT NOT NULL)")
    conexion.commit()
    conexion.close()

    conexion = conectar(ruta)
    conexion.close()

    assert "permisos_extra" in columnas(ruta, "usuarios")


def test_la_migracion_es_idempotente(tmp_path) -> None:
    ruta = tmp_path / "betterstock.db"
    for _ in range(3):
        conexion = conectar(ruta)
        conexion.close()
    assert columnas(ruta, "productos") == list(COLUMNAS_PRODUCTOS)
    assert columnas(ruta, "usuarios") == list(COLUMNAS_USUARIOS)


def test_una_base_nueva_tiene_tablas_premium_indices_y_version(tmp_path) -> None:
    ruta = tmp_path / "betterstock.db"
    conexion = conectar(ruta)
    try:
        assert conexion.execute("PRAGMA user_version").fetchone()[0] == VERSION_ESQUEMA
        tablas = {
            fila[0]
            for fila in conexion.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert {"presupuestos", "facturacion_config", "comprobantes",
                "facturacion_cola"} <= tablas
        indices = {fila[1] for fila in conexion.execute("PRAGMA index_list('ventas')")}
        assert "idx_ventas_fecha" in indices
    finally:
        conexion.close()


def test_las_tablas_premium_y_los_indices_sobreviven_varias_conexiones(tmp_path) -> None:
    ruta = tmp_path / "betterstock.db"
    for _ in range(3):
        conexion = conectar(ruta)
        assert conexion.execute("PRAGMA user_version").fetchone()[0] == VERSION_ESQUEMA
        conexion.close()
    assert "idx_ventas_fecha" in {
        fila[1] for fila in sqlite3.connect(str(ruta)).execute("PRAGMA index_list('ventas')")
    }


def test_una_base_vieja_recibe_tablas_premium_e_indice_de_productos(tmp_path) -> None:
    ruta = tmp_path / "betterstock.db"
    conexion = sqlite3.connect(str(ruta))
    conexion.execute("CREATE TABLE productos(codigo TEXT PRIMARY KEY, nombre TEXT NOT NULL)")
    conexion.commit()
    conexion.close()

    conexion = conectar(ruta)
    try:
        assert "codigo_barras" in columnas(ruta, "productos")
        indices = {fila[1] for fila in conexion.execute("PRAGMA index_list('productos')")}
        assert "idx_productos_barras" in indices
        assert "facturacion_cola" in {
            fila[0] for fila in conexion.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    finally:
        conexion.close()


def test_una_base_con_version_actual_pero_columna_faltante_se_migra_al_leer(tmp_path):
    from contextlib import closing
    import bst_core
    ruta = str(tmp_path / "historial.db")
    bst_core.db_inicializar(ruta)
    with closing(sqlite3.connect(ruta)) as conexion, conexion:
        conexion.execute("INSERT INTO productos(codigo,nombre,stock_actual,precio_venta) VALUES ('A1','Viejo',7,123.45)")
        conexion.execute("ALTER TABLE productos DROP COLUMN fecha_vencimiento")
        assert conexion.execute("PRAGMA user_version").fetchone()[0] == VERSION_ESQUEMA
    producto = bst_core.producto_buscar(ruta, "A1")
    assert producto["nombre"] == "Viejo"
    assert float(producto["stock_actual"]) == 7
    assert float(producto["precio_venta"]) == 123.45
    assert producto["fecha_vencimiento"] == ""
    assert "fecha_vencimiento" in columnas(ruta, "productos")
    with closing(sqlite3.connect(ruta)) as conexion, conexion:
        conexion.execute("ALTER TABLE productos DROP COLUMN fecha_vencimiento")
    bst_core.producto_actualizar_precios(ruta, [("A1", 125.75)])
    assert "fecha_vencimiento" in columnas(ruta, "productos")
    assert float(bst_core.producto_buscar(ruta, "A1")["precio_venta"]) == 125.75
