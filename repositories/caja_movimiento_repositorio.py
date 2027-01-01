from __future__ import annotations

from datetime import date
from pathlib import Path

from config import DATA_DIR
from models.caja_movimiento import CajaMovimiento
from repositories.sqlite import ruta_db
from utils import nucleo


class CajaMovimientoRepositorio:
    def __init__(self, ruta_archivo: str | Path = DATA_DIR / "caja_movimientos.db") -> None:
        self._ruta_archivo = Path(ruta_archivo)

    @property
    def ruta_archivo(self) -> Path:
        return self._ruta_archivo

    @property
    def columnas(self) -> tuple[str, ...]:
        return CajaMovimiento.COLUMNAS

    def inicializar(self) -> None:
        nucleo.nativo.db_inicializar(str(ruta_db(self._ruta_archivo)))

    def listar(self) -> list[CajaMovimiento]:
        return self._desde_nativo(nucleo.nativo.caja_listar(
            str(ruta_db(self._ruta_archivo))))

    def listar_del_dia(self, dia: date) -> list[CajaMovimiento]:
        return self.listar_rango(dia, dia)

    def listar_rango(self, desde: date, hasta: date) -> list[CajaMovimiento]:
        return self._desde_nativo(nucleo.nativo.caja_listar(
            str(ruta_db(self._ruta_archivo)),
            desde.isoformat(), hasta.isoformat()))

    def listar_intervalo(self, intervalo) -> list[CajaMovimiento]:
        return self._desde_nativo(nucleo.nativo.caja_listar_intervalo(
            str(ruta_db(self._ruta_archivo)),
            intervalo.inicio[0].isoformat(), intervalo.inicio[1],
            intervalo.fin[0].isoformat(), intervalo.fin[1],
            intervalo.incluir_fin))

    @staticmethod
    def _desde_nativo(filas) -> list[CajaMovimiento]:
        movimientos: list[CajaMovimiento] = []
        for fila in filas:
            try:
                movimientos.append(CajaMovimiento.from_dict(fila))
            except ValueError:
                continue
        return movimientos

    def obtener(self, id_movimiento: int) -> CajaMovimiento | None:
        fila = nucleo.nativo.caja_obtener(
            str(ruta_db(self._ruta_archivo)), int(id_movimiento))
        return CajaMovimiento.from_dict(fila) if fila is not None else None

    def agregar(self, movimiento: CajaMovimiento) -> CajaMovimiento:
        if movimiento.id_movimiento is not None:
            raise ValueError("El movimiento ya tiene un número asignado.")
        identificador = nucleo.nativo.caja_repo_agregar(
            str(ruta_db(self._ruta_archivo)),
            {
                "fecha_iso": movimiento.fecha.isoformat(),
                "hora": movimiento.hora,
                "tipo": movimiento.tipo,
                "concepto": movimiento.concepto,
                "categoria": movimiento.categoria,
                "importe": movimiento.importe,
                "usuario": movimiento.usuario,
                "anulado": movimiento.anulado,
                "anulado_por": movimiento.anulado_por,
                "motivo_anulacion": movimiento.motivo_anulacion,
            })
        movimiento.asignar_id(identificador)
        return movimiento

    def actualizar(self, movimiento: CajaMovimiento) -> None:
        if movimiento.id_movimiento is None:
            raise ValueError("El movimiento no tiene un número asignado.")
        nucleo.nativo.caja_repo_actualizar(
            str(ruta_db(self._ruta_archivo)),
            {
                "id_movimiento": movimiento.id_movimiento,
                "fecha_iso": movimiento.fecha.isoformat(),
                "hora": movimiento.hora,
                "tipo": movimiento.tipo,
                "concepto": movimiento.concepto,
                "categoria": movimiento.categoria,
                "importe": movimiento.importe,
                "usuario": movimiento.usuario,
                "anulado": movimiento.anulado,
                "anulado_por": movimiento.anulado_por,
                "motivo_anulacion": movimiento.motivo_anulacion,
            })

    def eliminar(self, id_movimiento: int) -> None:
        raise RuntimeError("No se pueden borrar movimientos de caja.")
