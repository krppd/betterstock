from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from utils import nucleo

DB_NOMBRE = "betterstock.db"

VERSION_ESQUEMA = int(nucleo.nativo.db_version_esquema())


def a_iso(fecha_ddmmaaaa: str) -> str:
    return datetime.strptime(fecha_ddmmaaaa, "%d/%m/%Y").strftime("%Y-%m-%d")


def de_iso(fecha_iso: str) -> str:
    return datetime.strptime(fecha_iso, "%Y-%m-%d").strftime("%d/%m/%Y")


def ruta_db(origen: str | Path) -> Path:
    texto = str(origen)
    if texto.endswith(".db"):
        return Path(texto)
    ruta = Path(origen)
    if ruta.is_dir():
        return ruta / DB_NOMBRE
    return ruta.parent / DB_NOMBRE


def conectar(origen: str | Path) -> sqlite3.Connection:
    ruta = ruta_db(origen)
    nucleo.nativo.db_inicializar(str(ruta))
    conexion = sqlite3.connect(str(ruta))
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA busy_timeout=5000")
    return conexion
