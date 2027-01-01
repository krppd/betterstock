from __future__ import annotations

from pathlib import Path

from config import DATA_DIR
from models.usuario import Usuario
from repositories.sqlite import ruta_db
from utils import nucleo


class UsuarioRepositorio:
    def __init__(self, ruta_archivo: str | Path = DATA_DIR / "usuarios.csv") -> None:
        self._ruta_archivo = Path(ruta_archivo)

    @property
    def ruta_archivo(self) -> Path:
        return self._ruta_archivo

    @property
    def columnas(self) -> tuple[str, ...]:
        return Usuario.COLUMNAS

    def inicializar(self) -> None:
        nucleo.nativo.db_inicializar(str(ruta_db(self._ruta_archivo)))

    def listar(self) -> list[Usuario]:
        return [Usuario.from_dict(fila) for fila in nucleo.nativo.usuario_listar(
            str(ruta_db(self._ruta_archivo)))]

    def buscar(self, nombre: str) -> Usuario | None:
        fila = nucleo.nativo.usuario_buscar(
            str(ruta_db(self._ruta_archivo)), nombre)
        return Usuario.from_dict(fila) if fila is not None else None

    def agregar(self, usuario: Usuario) -> None:
        nucleo.nativo.usuario_agregar(
            str(ruta_db(self._ruta_archivo)), usuario.to_dict())

    def guardar(self, usuario: Usuario) -> None:
        nucleo.nativo.usuario_guardar(
            str(ruta_db(self._ruta_archivo)), usuario.to_dict())
