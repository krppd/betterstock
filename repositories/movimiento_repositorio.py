from __future__ import annotations

from datetime import datetime
from pathlib import Path

from config import DATA_DIR
from models.movimiento import Movimiento
from repositories.sqlite import ruta_db
from utils import nucleo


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
        nucleo.nativo.db_inicializar(str(ruta_db(self._ruta_archivo)))

    def listar(self) -> list[Movimiento]:
        movimientos: list[Movimiento] = []
        for fila in nucleo.nativo.movimiento_listar(
                str(ruta_db(self._ruta_archivo))):
            try:
                movimientos.append(Movimiento.from_dict(fila))
            except ValueError:
                continue
        return movimientos

    def agregar(self, movimiento: Movimiento) -> Movimiento:
        if movimiento.id_movimiento is not None:
            raise ValueError("El movimiento ya tiene un número asignado.")
        fecha = movimiento.fecha
        if isinstance(fecha, datetime):
            fecha = fecha.date()
        identificador = nucleo.nativo.movimiento_agregar(
            str(ruta_db(self._ruta_archivo)),
            {
                "fecha_iso": fecha.isoformat(),
                "codigo_producto": movimiento.codigo_producto,
                "tipo": movimiento.tipo,
                "cantidad": movimiento.cantidad,
                "motivo": movimiento.motivo,
            })
        movimiento.asignar_id(identificador)
        return movimiento
