from __future__ import annotations

from pathlib import Path

from config import DATA_DIR
from models.categoria import Categoria
from repositories.sqlite import ruta_db
from utils import nucleo


class CategoriaRepositorio:
    def __init__(self, ruta_archivo: str | Path = DATA_DIR / "categorias.csv") -> None:
        self._ruta_archivo = Path(ruta_archivo)

    @property
    def ruta_archivo(self) -> Path:
        return self._ruta_archivo

    @property
    def columnas(self) -> tuple[str, ...]:
        return Categoria.COLUMNAS

    def inicializar(self) -> None:
        nucleo.nativo.db_inicializar(str(ruta_db(self._ruta_archivo)))

    def listar(self) -> list[Categoria]:
        return [Categoria.from_dict({"nombre": nombre})
                for nombre in nucleo.nativo.categoria_listar(
                    str(ruta_db(self._ruta_archivo)))]

    def existe(self, nombre: str) -> bool:
        return bool(nucleo.nativo.categoria_existe(
            str(ruta_db(self._ruta_archivo)), nombre))

    def agregar(self, categoria: Categoria) -> None:
        nucleo.nativo.categoria_agregar(
            str(ruta_db(self._ruta_archivo)), categoria.nombre)
