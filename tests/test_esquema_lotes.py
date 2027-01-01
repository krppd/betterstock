from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date

import pytest

from repositories.producto_repositorio import ProductoRepositorio
from repositories.sqlite import VERSION_ESQUEMA, conectar

ESQUEMA = """CREATE TABLE IF NOT EXISTS productos(codigo TEXT PRIMARY KEY, codigo_barras TEXT DEFAULT '', nombre TEXT NOT NULL, categoria TEXT DEFAULT '', unidad_medida TEXT DEFAULT '', precio_costo REAL DEFAULT 0, precio_venta REAL DEFAULT 0, stock_actual INTEGER DEFAULT 0, stock_minimo INTEGER DEFAULT 0, alicuota_iva REAL DEFAULT 21.0, precio_oferta REAL DEFAULT 0, promo_cantidad INTEGER DEFAULT 0, promo_precio REAL DEFAULT 0, fecha_vencimiento TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS movimientos(id_movimiento INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, codigo_producto TEXT NOT NULL, tipo TEXT NOT NULL, cantidad INTEGER NOT NULL, motivo TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS categorias(nombre TEXT PRIMARY KEY COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS usuarios(usuario TEXT PRIMARY KEY, password_hash TEXT NOT NULL, permiso TEXT DEFAULT 'vendedor', permisos_extra TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS comercio(nombre TEXT NOT NULL, direccion TEXT DEFAULT '', cuit TEXT DEFAULT '', telefono TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS clientes(codigo INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL UNIQUE COLLATE NOCASE, telefono TEXT DEFAULT '', limite REAL DEFAULT 0, activo INTEGER DEFAULT 1, doc_tipo INTEGER DEFAULT 99, doc_nro TEXT DEFAULT '', cond_iva INTEGER DEFAULT 5, email TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS cuenta_movimientos(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, cliente TEXT NOT NULL, tipo TEXT NOT NULL, importe REAL NOT NULL, detalle TEXT DEFAULT '', medio TEXT DEFAULT '', usuario TEXT DEFAULT '', hora TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS ventas(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, hora TEXT NOT NULL, total REAL DEFAULT 0, detalle TEXT DEFAULT '', descuento_global REAL DEFAULT 0, recargo REAL DEFAULT 0, monto_recibido REAL DEFAULT 0, vuelto REAL DEFAULT 0, estado TEXT DEFAULT 'activa', medio_pago TEXT DEFAULT '', datos_pago TEXT DEFAULT '', usuario TEXT DEFAULT '', cliente TEXT DEFAULT '', pagos TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS cierres(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, hora TEXT NOT NULL, cantidad_ventas INTEGER DEFAULT 0, total_esperado REAL DEFAULT 0, efectivo_esperado REAL DEFAULT 0, declarado REAL DEFAULT 0, diferencia REAL DEFAULT 0, sobrante REAL DEFAULT 0, faltante REAL DEFAULT 0, notas TEXT DEFAULT '', medios TEXT DEFAULT '', usuario TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS turnos(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha_apertura TEXT NOT NULL, hora_apertura TEXT NOT NULL, usuario_apertura TEXT DEFAULT '', fondo_inicial REAL DEFAULT 0, fecha_cierre TEXT DEFAULT '', hora_cierre TEXT DEFAULT '', usuario_cierre TEXT DEFAULT '', cantidad_ventas INTEGER DEFAULT 0, total_esperado REAL DEFAULT 0, efectivo_esperado REAL DEFAULT 0, declarado REAL DEFAULT 0, diferencia REAL DEFAULT 0, sobrante REAL DEFAULT 0, faltante REAL DEFAULT 0, medios TEXT DEFAULT '', notas TEXT DEFAULT '', estado TEXT DEFAULT 'abierto');
CREATE TABLE IF NOT EXISTS importaciones(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, archivo TEXT NOT NULL, creados INTEGER DEFAULT 0, actualizados INTEGER DEFAULT 0, omitidos INTEGER DEFAULT 0, errores INTEGER DEFAULT 0, backup TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS codigos_anulacion(id INTEGER PRIMARY KEY AUTOINCREMENT, etiqueta TEXT DEFAULT '', hash_codigo TEXT NOT NULL, salt TEXT NOT NULL, creado TEXT NOT NULL, activo INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS proveedores(id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL UNIQUE COLLATE NOCASE, cuit TEXT DEFAULT '', telefono TEXT DEFAULT '', email TEXT DEFAULT '', notas TEXT DEFAULT '', activo INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS compras(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, proveedor_id INTEGER NOT NULL, tipo_comprobante TEXT DEFAULT 'remito', numero_comprobante TEXT DEFAULT '', ajuste REAL DEFAULT 0, total REAL DEFAULT 0, usuario TEXT DEFAULT '', anulada INTEGER DEFAULT 0, anulada_por TEXT DEFAULT '', motivo_anulacion TEXT DEFAULT '', notas TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS compra_items(id INTEGER PRIMARY KEY AUTOINCREMENT, compra_id INTEGER NOT NULL, codigo_producto TEXT NOT NULL, cantidad REAL NOT NULL, costo_unitario REAL NOT NULL, alicuota_iva REAL DEFAULT 21, costo_anterior REAL DEFAULT 0, subtotal REAL NOT NULL);
CREATE TABLE IF NOT EXISTS caja_movimientos(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, hora TEXT NOT NULL, tipo TEXT NOT NULL, concepto TEXT NOT NULL, categoria TEXT DEFAULT '', importe REAL NOT NULL, usuario TEXT DEFAULT '', anulado INTEGER DEFAULT 0, anulado_por TEXT DEFAULT '', motivo_anulacion TEXT DEFAULT '');
CREATE TRIGGER IF NOT EXISTS impedir_borrado_caja_movimientos BEFORE DELETE ON caja_movimientos BEGIN SELECT RAISE(ABORT, 'No se pueden borrar movimientos de caja'); END;
CREATE TABLE IF NOT EXISTS devoluciones(id INTEGER PRIMARY KEY AUTOINCREMENT, venta_id INTEGER NOT NULL, fecha TEXT NOT NULL, hora TEXT NOT NULL, usuario TEXT DEFAULT '', total REAL DEFAULT 0, anulada INTEGER DEFAULT 0, motivo TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS devolucion_items(id INTEGER PRIMARY KEY AUTOINCREMENT, devolucion_id INTEGER NOT NULL, codigo_producto TEXT NOT NULL, cantidad REAL NOT NULL, precio_unitario REAL NOT NULL, subtotal REAL NOT NULL);
CREATE TABLE IF NOT EXISTS presupuestos(id INTEGER PRIMARY KEY AUTOINCREMENT, numero INTEGER, fecha TEXT NOT NULL, hora TEXT NOT NULL, cliente_codigo TEXT DEFAULT '', total REAL DEFAULT 0, detalle TEXT DEFAULT '', estado TEXT DEFAULT 'pendiente', notas TEXT DEFAULT '', validez_dias INTEGER DEFAULT 2);
CREATE TABLE IF NOT EXISTS facturacion_config(
    id INTEGER PRIMARY KEY CHECK (id = 1),
    cuit TEXT NOT NULL DEFAULT '',
    pto_vta INTEGER NOT NULL DEFAULT 1,
    modo TEXT NOT NULL DEFAULT 'homologacion',
    condicion_iva TEXT NOT NULL DEFAULT 'monotributo',
    habilitado INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS comprobantes(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    id_venta INTEGER,
    tipo_cbte INTEGER NOT NULL,
    pto_vta INTEGER NOT NULL,
    nro_cbte INTEGER NOT NULL,
    fecha_emision TEXT NOT NULL,
    cuit_emisor TEXT NOT NULL,
    doc_tipo INTEGER NOT NULL,
    doc_nro TEXT NOT NULL,
    total REAL NOT NULL,
    neto REAL NOT NULL,
    iva REAL DEFAULT 0.0,
    condicion_iva_receptor INTEGER DEFAULT 5,
    cae TEXT DEFAULT '',
    vto_cae TEXT DEFAULT '',
    resultado TEXT DEFAULT '',
    estado TEXT NOT NULL DEFAULT 'pendiente',
    observaciones TEXT DEFAULT '',
    error_mensaje TEXT DEFAULT '',
    receptor_nombre TEXT DEFAULT '',
    id_cbte_asociado INTEGER,
    creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS facturacion_cola(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    id_venta INTEGER NOT NULL UNIQUE,
    cliente_codigo TEXT DEFAULT '',
    estado TEXT NOT NULL DEFAULT 'pendiente',
    intentos INTEGER NOT NULL DEFAULT 0,
    proximo_intento TEXT DEFAULT '',
    ultimo_error TEXT DEFAULT '',
    creado_en TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);"""

INDICES = """CREATE INDEX IF NOT EXISTS idx_movimientos_fecha ON movimientos(fecha);
CREATE INDEX IF NOT EXISTS idx_movimientos_producto ON movimientos(codigo_producto);
CREATE INDEX IF NOT EXISTS idx_ventas_fecha ON ventas(fecha);
CREATE INDEX IF NOT EXISTS idx_cuenta_cliente ON cuenta_movimientos(cliente);
CREATE INDEX IF NOT EXISTS idx_cuenta_fecha ON cuenta_movimientos(fecha);
CREATE INDEX IF NOT EXISTS idx_compras_fecha ON compras(fecha);
CREATE INDEX IF NOT EXISTS idx_compra_items_compra ON compra_items(compra_id);
CREATE INDEX IF NOT EXISTS idx_devoluciones_venta ON devoluciones(venta_id);
CREATE INDEX IF NOT EXISTS idx_devoluciones_fecha ON devoluciones(fecha);
CREATE INDEX IF NOT EXISTS idx_devolucion_items_devolucion ON devolucion_items(devolucion_id);
CREATE INDEX IF NOT EXISTS idx_caja_fecha ON caja_movimientos(fecha);
CREATE INDEX IF NOT EXISTS idx_productos_barras ON productos(codigo_barras);
CREATE INDEX IF NOT EXISTS idx_comprobantes_venta ON comprobantes(id_venta);
CREATE INDEX IF NOT EXISTS idx_comprobantes_numero ON comprobantes(pto_vta, tipo_cbte, nro_cbte);
CREATE INDEX IF NOT EXISTS idx_facturacion_cola_estado ON facturacion_cola(estado);"""



def _base_version_1(ruta):
    with closing(sqlite3.connect(ruta)) as db, db:
        db.executescript(ESQUEMA)
        db.executescript(INDICES)
        db.execute("PRAGMA user_version = 1")
        db.execute(
            "INSERT INTO productos(codigo,nombre,stock_actual,fecha_vencimiento)"
            " VALUES('001A','Cable',2.375,'2028-12-31')"
        )
        db.execute(
            "INSERT INTO movimientos(fecha,codigo_producto,tipo,cantidad)"
            " VALUES('2026-12-18','001A','entrada',2.375)"
        )


def test_free_prepara_una_base_nueva_sin_lotes_ni_respaldo(tmp_path):
    ruta = tmp_path / "betterstock.db"
    with closing(conectar(ruta)) as db:
        for tabla in ("lote_productos", "producto_lotes", "lote_movimientos"):
            assert db.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0] == 0
        assert db.execute("PRAGMA user_version").fetchone()[0] == VERSION_ESQUEMA
    assert not list(tmp_path.glob("*.bak"))


def test_free_preserva_stock_fecha_y_movimientos_legacy_y_respalda_una_vez(tmp_path):
    ruta = tmp_path / "betterstock.db"
    _base_version_1(ruta)
    for _ in range(2):
        with closing(conectar(ruta)) as db:
            producto = db.execute(
                "SELECT codigo,stock_actual,fecha_vencimiento,identidad_lotes FROM productos"
            ).fetchone()
            assert tuple(producto) == ("001A", 2.375, "2028-12-31", None)
            assert db.execute("SELECT cantidad FROM movimientos").fetchone()[0] == 2.375
            assert db.execute("SELECT count(*) FROM lote_productos").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM producto_lotes").fetchone()[0] == 0

    respaldos = list(tmp_path.glob("betterstock.db.pre-lotes-*.bak"))
    assert len(respaldos) == 1
    with closing(sqlite3.connect(respaldos[0])) as copia:
        assert copia.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert copia.execute(
            "SELECT codigo,stock_actual,fecha_vencimiento FROM productos"
        ).fetchone() == ("001A", 2.375, "2028-12-31")
        assert copia.execute("SELECT cantidad FROM movimientos").fetchone() == (2.375,)
        assert not copia.execute(
            "SELECT 1 FROM sqlite_schema WHERE name = 'producto_lotes'"
        ).fetchone()


def test_free_no_deja_una_migracion_parcial_ante_esquema_conflictivo(tmp_path):
    ruta = tmp_path / "betterstock.db"
    _base_version_1(ruta)
    with closing(sqlite3.connect(ruta)) as db, db:
        db.execute("CREATE TABLE producto_lotes(otro TEXT)")
        db.execute("INSERT INTO producto_lotes VALUES('sin cambios')")
    with pytest.raises(sqlite3.OperationalError):
        conectar(ruta)
    with closing(sqlite3.connect(ruta)) as db:
        assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'lote_productos'").fetchone()
        assert "identidad_lotes" not in [fila[1] for fila in db.execute("PRAGMA table_info(productos)")]
        assert db.execute("SELECT otro FROM producto_lotes").fetchone() == ("sin cambios",)
        assert db.execute("SELECT stock_actual FROM productos").fetchone() == (2.375,)


def test_fallo_tardio_de_migracion_conserva_el_esquema_y_los_datos(tmp_path):
    ruta = tmp_path / "anterior.db"
    with closing(sqlite3.connect(ruta)) as db, db:
        db.executescript("""
            CREATE TABLE productos(codigo TEXT PRIMARY KEY, nombre TEXT, stock_actual REAL);
            INSERT INTO productos VALUES ('A', 'Agua', 3.125);
            CREATE TABLE ventas(id INTEGER PRIMARY KEY, detalle TEXT);
            INSERT INTO ventas VALUES (1, 'A;Agua;2;10.00');
            CREATE TABLE cuenta_movimientos(fecha TEXT, cliente TEXT, tipo TEXT, importe REAL);
            INSERT INTO cuenta_movimientos VALUES ('2024-01-02', '7', 'cargo', 20);
        """)
        anterior = list(db.iterdump())
    with pytest.raises(sqlite3.OperationalError, match="fecha"):
        ProductoRepositorio(ruta).inicializar()
    with closing(sqlite3.connect(ruta)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (0,)
        assert list(db.iterdump()) == anterior
    respaldo, = tmp_path.glob("anterior.db.pre-lotes-*.bak")
    with closing(sqlite3.connect(respaldo)) as db:
        assert list(db.iterdump()) == anterior


def test_primera_escritura_en_base_v1_respalda_antes_de_modificar(tmp_path):
    ruta = tmp_path / "anterior.db"
    _base_version_1(ruta)
    repositorio = ProductoRepositorio(ruta)
    repositorio.actualizar_precios({"001A": 17.5})
    repositorio.actualizar_precios({"001A": 18})
    respaldo, = tmp_path.glob("anterior.db.pre-lotes-*.bak")
    with closing(sqlite3.connect(respaldo)) as db:
        assert db.execute("SELECT precio_venta, stock_actual FROM productos").fetchall() == [(0, 2.375)]
    with closing(sqlite3.connect(ruta)) as db:
        assert db.execute("SELECT precio_venta, identidad_lotes FROM productos").fetchall() == [(18, None)]


def test_free_conserva_lotes_de_otra_edicion_sin_reasignarlos_a_un_codigo_reusado(tmp_path):
    ruta = tmp_path / "betterstock.db"
    _base_version_1(ruta)
    with closing(conectar(ruta)) as db, db:
        db.execute("INSERT INTO lote_productos VALUES('ancla','001A',2375,1)")
        db.execute("UPDATE productos SET identidad_lotes='ancla' WHERE codigo='001A'")
        db.execute(
            "INSERT INTO producto_lotes VALUES(1,'ancla','L-42','2027-01-01',1375)"
        )
        db.execute(
            "INSERT INTO lote_movimientos VALUES(1,1,1,'asignacion',1375,'2026-12-18','operador')"
        )
        datos = tuple(db.execute("SELECT * FROM producto_lotes").fetchone())
        movimientos = tuple(db.execute("SELECT * FROM lote_movimientos").fetchone())

    repositorio = ProductoRepositorio(ruta)
    producto = repositorio.buscar("001A")
    assert producto.stock_actual == 2.375
    assert producto.fecha_vencimiento == date(2028, 12, 31)
    producto.nombre = "Cable actualizado"
    repositorio.guardar(producto)
    with closing(conectar(ruta)) as db:
        assert db.execute("SELECT identidad_lotes FROM productos").fetchone()[0] == "ancla"

    repositorio.eliminar("001A")
    repositorio.guardar(producto)
    with closing(conectar(ruta)) as db:
        assert db.execute("SELECT identidad_lotes FROM productos").fetchone()[0] is None
        assert tuple(db.execute("SELECT * FROM producto_lotes").fetchone()) == datos
        assert tuple(db.execute("SELECT * FROM lote_movimientos").fetchone()) == movimientos
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert len(list(tmp_path.glob("*.bak"))) == 1
