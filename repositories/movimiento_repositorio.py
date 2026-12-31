from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sqlite3

from config import DATA_DIR
from models.movimiento import Movimiento
from repositories.sqlite import conectar, de_iso, ruta_db, transaccion_escritura


def _fila(fila) -> dict[str, str]:
    datos = {clave: "" if fila[clave] is None else str(fila[clave]) for clave in Movimiento.COLUMNAS}
    datos["fecha"] = de_iso(datos["fecha"])
    return datos


_COLUMNAS = "id_movimiento, fecha, codigo_producto, tipo, cantidad, motivo"


class MovimientoRepositorio:
    def __init__(self, ruta_archivo: str | Path = DATA_DIR / "movimientos.csv") -> None:
        self._ruta_archivo = Path(ruta_archivo)

    @property
    def ruta_archivo(self) -> Path:
        return self._ruta_archivo

    @property
    def columnas(self) -> tuple[str, ...]:
        return Movimiento.COLUMNAS

    def inicializar(self) -> None:
        conexion = conectar(ruta_db(self._ruta_archivo))
        conexion.close()

    def listar(self) -> list[Movimiento]:
        conexion = conectar(ruta_db(self._ruta_archivo))
        try:
            filas = conexion.execute(
                f"SELECT {_COLUMNAS} FROM movimientos ORDER BY id_movimiento"
            ).fetchall()
        finally:
            conexion.close()
        movimientos: list[Movimiento] = []
        for fila in filas:
            try:
                movimientos.append(Movimiento.from_dict(_fila(fila)))
            except ValueError:
                continue
        return movimientos

    def agregar(self, movimiento: Movimiento, *,
                conexion: sqlite3.Connection | None = None) -> Movimiento:
        if movimiento.id_movimiento is not None:
            raise ValueError("El movimiento ya tiene un número asignado.")
        fecha = movimiento.fecha
        if isinstance(fecha, datetime):
            fecha = fecha.date()
        with transaccion_escritura(self._ruta_archivo, conexion) as db:
            cursor = db.execute(
                "INSERT INTO movimientos(fecha, codigo_producto, tipo, cantidad, motivo)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    fecha.isoformat(),
                    movimiento.codigo_producto,
                    movimiento.tipo,
                    movimiento.cantidad,
                    movimiento.motivo,
                ),
            )
            if cursor.rowcount != 1:
                raise sqlite3.IntegrityError("No se registró el movimiento de stock.")
        movimiento.asignar_id(cursor.lastrowid)
        return movimiento
