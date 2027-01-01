from __future__ import annotations

from typing import Self

from models.entidad import Entidad
from utils import nucleo


class Comercio(Entidad):
    COLUMNAS: tuple[str, ...] = ("nombre", "direccion", "cuit", "telefono")

    def __init__(self, nombre: str, direccion: str, cuit: str, telefono: str) -> None:
        datos = nucleo.nativo.comercio_normalizar({
            "nombre": nombre, "direccion": direccion,
            "cuit": cuit, "telefono": telefono,
        })
        self._nombre = datos["nombre"]
        self._direccion = datos["direccion"]
        self._cuit = datos["cuit"]
        self._telefono = datos["telefono"]

    @property
    def nombre(self) -> str:
        return self._nombre

    @property
    def direccion(self) -> str:
        return self._direccion

    @property
    def cuit(self) -> str:
        return self._cuit

    @property
    def telefono(self) -> str:
        return self._telefono

    @property
    def identificador(self) -> str:
        return self._nombre

    def to_dict(self) -> dict[str, str]:
        return {
            "nombre": self._nombre,
            "direccion": self._direccion,
            "cuit": self._cuit,
            "telefono": self._telefono,
        }

    @classmethod
    def from_dict(cls, datos: dict[str, str]) -> Self:
        return cls(
            datos.get("nombre") or "",
            datos.get("direccion") or "",
            datos.get("cuit") or "",
            datos.get("telefono") or "",
        )

    def __str__(self) -> str:
        return self._nombre