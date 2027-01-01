from __future__ import annotations

from typing import Self

from models.entidad import Entidad
from utils import nucleo

COSTOS_BCRYPT = 12


class Usuario(Entidad):
    COLUMNAS: tuple[str, ...] = ("usuario", "password_hash", "permiso")

    PREFIJO_BCRYPT = "$2b$"
    LONGITUD_SHA256 = 64

    PERMISO_ADMIN = "administrador"
    PERMISO_VENDEDOR = "vendedor"
    ETIQUETAS_PERMISO: dict[str, str] = {
        PERMISO_ADMIN: "Administrador",
        PERMISO_VENDEDOR: "Vendedor",
    }

    def __init__(self, nombre: str, password_hash: str, permiso: str = "") -> None:
        self._nombre, self._password_hash, self._permiso = (
            nucleo.nativo.usuario_normalizar(nombre, password_hash, permiso))

    @classmethod
    def crear(cls, nombre: str, password: str, permiso: str = "") -> Usuario:
        return cls(nombre, cls.hashear_password(password), permiso)

    @staticmethod
    def hashear_password(password: str) -> str:
        return nucleo.nativo.usuario_hashear_password(password, COSTOS_BCRYPT)

    @property
    def nombre(self) -> str:
        return self._nombre

    @property
    def permiso(self) -> str:
        return self._permiso

    @permiso.setter
    def permiso(self, valor: str) -> None:
        self._permiso = nucleo.nativo.usuario_normalizar_permiso(valor)

    def etiqueta_permiso(self) -> str:
        return self.ETIQUETAS_PERMISO.get(self._permiso, "Vendedor")

    @property
    def identificador(self) -> str:
        return self._nombre

    @classmethod
    def es_admin(cls, permiso: str) -> bool:
        return permiso == cls.PERMISO_ADMIN

    def verificar_password(self, password: str) -> bool:
        return bool(nucleo.nativo.usuario_verificar_password(
            password, self._password_hash))

    def necesita_rehash(self) -> bool:
        return not self._password_hash.startswith(self.PREFIJO_BCRYPT)

    def actualizar_password(self, password: str) -> None:
        self._password_hash = self.hashear_password(password)

    @staticmethod
    def hashear_password_viejo(password: str) -> str:
        return nucleo.nativo.usuario_hash_viejo(password)

    def to_dict(self) -> dict[str, str]:
        return {"usuario": self._nombre, "password_hash": self._password_hash,
                "permiso": self._permiso}

    @classmethod
    def from_dict(cls, datos: dict[str, str]) -> Self:
        return cls(datos.get("usuario") or "", datos.get("password_hash") or "",
                   datos.get("permiso") or "")

    def __str__(self) -> str:
        return self._nombre

    def __repr__(self) -> str:
        return f"Usuario({self._nombre!r})"