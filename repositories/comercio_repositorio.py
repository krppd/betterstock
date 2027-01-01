from __future__ import annotations

from pathlib import Path

from config import DATA_DIR
from models.comercio import Comercio
from repositories.sqlite import ruta_db
from utils import nucleo


class ComercioRepositorio:
    def __init__(self, ruta_archivo: str | Path = DATA_DIR / "comercio.csv") -> None:
        self._ruta_archivo = Path(ruta_archivo)

    @property
    def ruta_archivo(self) -> Path:
        return self._ruta_archivo

    @property
    def columnas(self) -> tuple[str, ...]:
        return Comercio.COLUMNAS

    def inicializar(self) -> None:
        nucleo.nativo.db_inicializar(str(ruta_db(self._ruta_archivo)))

    def guardar(self, comercio: Comercio) -> None:
        nucleo.nativo.comercio_guardar(
            str(ruta_db(self._ruta_archivo)), comercio.to_dict())

    def obtener(self) -> Comercio | None:
        fila = nucleo.nativo.comercio_obtener(
            str(ruta_db(self._ruta_archivo)))
        return Comercio.from_dict(fila) if fila is not None else None
