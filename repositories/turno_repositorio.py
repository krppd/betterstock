from __future__ import annotations

from datetime import date
from pathlib import Path

from config import DATA_DIR
from models.turno import Turno
from repositories.sqlite import a_iso, ruta_db
from utils import nucleo


class TurnoRepositorio:
    def __init__(self, ruta_archivo: str | Path = DATA_DIR / "turnos.csv") -> None:
        self._ruta_archivo = Path(ruta_archivo)

    @property
    def ruta_archivo(self) -> Path:
        return self._ruta_archivo

    @property
    def columnas(self) -> tuple[str, ...]:
        return Turno.COLUMNAS

    def inicializar(self) -> None:
        nucleo.nativo.db_inicializar(str(ruta_db(self._ruta_archivo)))

    def listar(self) -> list[Turno]:
        turnos: list[Turno] = []
        for fila in nucleo.nativo.turno_repo_listar(
                str(ruta_db(self._ruta_archivo))):
            try:
                turnos.append(Turno.from_dict(fila))
            except ValueError:
                continue
        return turnos

    def buscar(self, id_turno: int) -> Turno | None:
        fila = nucleo.nativo.turno_repo_buscar(
            str(ruta_db(self._ruta_archivo)), int(id_turno))
        if fila is None:
            return None
        try:
            return Turno.from_dict(fila)
        except ValueError:
            return None

    def abierto(self) -> Turno | None:
        fila = nucleo.nativo.turno_repo_abierto(
            str(ruta_db(self._ruta_archivo)))
        if fila is None:
            return None
        try:
            return Turno.from_dict(fila)
        except ValueError:
            return None

    def agregar(self, turno: Turno) -> None:
        if turno.id_turno is not None:
            raise ValueError("El turno ya tiene un número asignado.")
        datos = turno.to_dict()
        datos["fecha_apertura"] = a_iso(datos["fecha_apertura"])
        if datos["fecha_cierre"]:
            datos["fecha_cierre"] = a_iso(datos["fecha_cierre"])
        identificador = nucleo.nativo.turno_repo_agregar(
            str(ruta_db(self._ruta_archivo)), datos)
        turno.asignar_id(identificador)

    def actualizar(self, turno: Turno) -> None:
        if turno.id_turno is None:
            raise ValueError("El turno no tiene un número asignado.")
        datos = turno.to_dict()
        datos["fecha_apertura"] = a_iso(datos["fecha_apertura"])
        if datos["fecha_cierre"]:
            datos["fecha_cierre"] = a_iso(datos["fecha_cierre"])
        datos["id_turno"] = int(turno.id_turno)
        nucleo.nativo.turno_repo_actualizar(
            str(ruta_db(self._ruta_archivo)), datos)

    def historial(self, limite: int | None = None) -> list[Turno]:
        turnos = list(reversed(self.listar()))
        if limite is not None:
            turnos = turnos[:max(limite, 0)]
        return turnos

    def del_dia(self, dia: date) -> list[Turno]:
        return [turno for turno in reversed(self.listar())
                if turno.fecha_apertura == dia]
