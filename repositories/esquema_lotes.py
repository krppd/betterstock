from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

ESQUEMA_LOTES = (
    """CREATE TABLE lote_productos(
        identidad TEXT PRIMARY KEY NOT NULL,
        codigo_origen TEXT NOT NULL,
        stock_control_milesimas INTEGER NOT NULL CHECK(
            typeof(stock_control_milesimas)='integer' AND stock_control_milesimas BETWEEN 0 AND 999999999),
        movimiento_control INTEGER NOT NULL DEFAULT 0
    )""",
    "ALTER TABLE productos ADD COLUMN identidad_lotes TEXT REFERENCES lote_productos(identidad)",
    """CREATE UNIQUE INDEX idx_productos_identidad_lotes
       ON productos(identidad_lotes) WHERE identidad_lotes IS NOT NULL""",
    """CREATE TABLE producto_lotes(
        id INTEGER PRIMARY KEY,
        identidad_producto TEXT NOT NULL REFERENCES lote_productos(identidad),
        numero_lote TEXT NOT NULL CHECK(length(trim(numero_lote)) BETWEEN 1 AND 80),
        fecha_vencimiento TEXT CHECK(fecha_vencimiento IS NULL OR
          (length(fecha_vencimiento)=10 AND fecha_vencimiento GLOB
          '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]')),
        saldo_milesimas INTEGER NOT NULL DEFAULT 0 CHECK(
            typeof(saldo_milesimas)='integer' AND saldo_milesimas BETWEEN 0 AND 999999999),
        UNIQUE(identidad_producto,numero_lote)
    )""",
    """CREATE INDEX idx_producto_lotes_vencimiento ON producto_lotes(fecha_vencimiento)
       WHERE fecha_vencimiento IS NOT NULL""",
    """CREATE TABLE lote_movimientos(
        id INTEGER PRIMARY KEY,
        lote_id INTEGER NOT NULL REFERENCES producto_lotes(id),
        id_movimiento INTEGER REFERENCES movimientos(id_movimiento),
        tipo TEXT NOT NULL,
        cantidad_milesimas INTEGER NOT NULL CHECK(
           typeof(cantidad_milesimas)='integer' AND cantidad_milesimas<>0),
        fecha TEXT NOT NULL,
        usuario TEXT NOT NULL
    )""",
    "CREATE INDEX idx_lote_movimientos_lote ON lote_movimientos(lote_id,id)",
)


def _existe(conexion: sqlite3.Connection, tipo: str, nombre: str) -> bool:
    return conexion.execute(
        "SELECT 1 FROM sqlite_schema WHERE type=? AND name=?", (tipo, nombre)
    ).fetchone() is not None


def _resguardar(ruta: Path) -> None:
    with NamedTemporaryFile(dir=ruta.parent, prefix=ruta.name + ".pre-lotes-", suffix=".bak", delete=False) as archivo:
        destino = Path(archivo.name)
    try:
        with closing(sqlite3.connect(ruta.resolve().as_uri() + "?mode=ro", uri=True)) as origen:
            with closing(sqlite3.connect(destino)) as copia:
                origen.backup(copia)
                if copia.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise sqlite3.DatabaseError("No se pudo verificar el respaldo previo a lotes.")
    except BaseException:
        destino.unlink(missing_ok=True)
        raise


def preparar_lotes(conexion: sqlite3.Connection, ruta: Path, *, respaldar: bool) -> None:
    if _existe(conexion, "index", "idx_lote_movimientos_lote"):
        return
    conexion.execute("BEGIN IMMEDIATE")
    try:
        if not _existe(conexion, "index", "idx_lote_movimientos_lote"):
            if respaldar:
                _resguardar(ruta)
            for sentencia in ESQUEMA_LOTES:
                conexion.execute(sentencia)
        conexion.commit()
    except BaseException:
        conexion.rollback()
        raise
