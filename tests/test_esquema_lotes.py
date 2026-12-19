from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date

import pytest

from repositories.producto_repositorio import ProductoRepositorio
from repositories.sqlite import ESQUEMA, INDICES, VERSION_ESQUEMA, conectar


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
