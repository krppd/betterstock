from __future__ import annotations

from datetime import date
from pathlib import Path

from config import DATA_DIR
from models.cierre import CierreRegistrado
from repositories.sqlite import a_iso, ruta_db
from utils import nucleo


class CierreRepositorio:
    def __init__(self, ruta_archivo: str | Path = DATA_DIR / "cierres.csv") -> None:
        self._ruta_archivo = Path(ruta_archivo)

    @property
    def ruta_archivo(self) -> Path:
        return self._ruta_archivo

    @property
    def columnas(self) -> tuple[str, ...]:
        return CierreRegistrado.COLUMNAS

    def inicializar(self) -> None:
        nucleo.nativo.db_inicializar(str(ruta_db(self._ruta_archivo)))

    def listar(self) -> list[CierreRegistrado]:
        cierres: list[CierreRegistrado] = []
        for fila in nucleo.nativo.cierre_repo_listar(
                str(ruta_db(self._ruta_archivo))):
            try:
                cierres.append(CierreRegistrado.from_dict(fila))
            except ValueError:
                continue
        return cierres

    def agregar(self, cierre: CierreRegistrado) -> None:
        datos = cierre.to_dict()
        datos["fecha"] = a_iso(datos["fecha"])
        nucleo.nativo.cierre_repo_agregar(
            str(ruta_db(self._ruta_archivo)), datos)

    def del_dia(self, dia: date) -> list[CierreRegistrado]:
        cierres: list[CierreRegistrado] = []
        for fila in nucleo.nativo.cierre_repo_del_dia(
                str(ruta_db(self._ruta_archivo)), dia.isoformat()):
            try:
                cierres.append(CierreRegistrado.from_dict(fila))
            except ValueError:
                continue
        return cierres

    def ya_cerrado(self, dia: date) -> bool:
        return bool(nucleo.nativo.cierre_ya_cerrado(
            str(ruta_db(self._ruta_archivo)), dia.isoformat()))
