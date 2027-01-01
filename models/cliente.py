from __future__ import annotations

from typing import Self

from models.entidad import Entidad
from utils import nucleo


class Cliente(Entidad):
    COLUMNAS: tuple[str, ...] = (
        "codigo", "nombre", "telefono", "activo",
        "doc_tipo", "doc_nro", "cond_iva", "email",
    )

    def __init__(self, nombre: str, telefono: str = "", *,
                 activo: bool = True, codigo: int | None = None,
                 doc_tipo: int = 99, doc_nro: str = "", cond_iva: int = 5,
                 email: str = "") -> None:
        datos = nucleo.nativo.cliente_normalizar({
            "nombre": nombre, "telefono": telefono, "activo": activo,
            "codigo": codigo, "doc_tipo": doc_tipo, "doc_nro": doc_nro,
            "cond_iva": cond_iva, "email": email, "desde_fila": False,
        })
        self._aplicar_nativo(datos)

    def _aplicar_nativo(self, datos: dict) -> None:
        self._codigo = datos["codigo"]
        self._nombre = datos["nombre"]
        self._telefono = datos["telefono"]
        self._activo = bool(datos["activo"])
        self._doc_tipo = int(datos["doc_tipo"])
        self._doc_nro = datos["doc_nro"]
        self._cond_iva = int(datos["cond_iva"])
        self._email = datos["email"]

    @property
    def codigo(self) -> int | None:
        return self._codigo

    @property
    def nombre(self) -> str:
        return self._nombre

    @property
    def telefono(self) -> str:
        return self._telefono

    @property
    def activo(self) -> bool:
        return self._activo

    @property
    def doc_tipo(self) -> int:
        return self._doc_tipo

    @property
    def doc_nro(self) -> str:
        return self._doc_nro

    @property
    def cond_iva(self) -> int:
        return self._cond_iva

    @property
    def email(self) -> str:
        return self._email

    @property
    def identificador(self) -> str:
        return str(self._codigo or "")

    def asignar_codigo(self, codigo: int) -> None:
        if self._codigo is not None:
            raise ValueError("El cliente ya tiene un código asignado.")
        self._codigo = codigo

    def to_dict(self) -> dict[str, str]:
        return {
            "codigo": self.identificador,
            "nombre": self._nombre,
            "telefono": self._telefono,
            "activo": "1" if self._activo else "0",
            "doc_tipo": str(self._doc_tipo),
            "doc_nro": self._doc_nro,
            "cond_iva": str(self._cond_iva),
            "email": self._email,
        }

    @classmethod
    def from_dict(cls, datos: dict[str, str]) -> Self:
        cliente = cls.__new__(cls)
        cliente._cargar_fila(datos)
        return cliente

    def _cargar_fila(self, datos: dict[str, str]) -> None:
        normalizado = nucleo.nativo.cliente_normalizar({
            "nombre": datos.get("nombre") or "",
            "telefono": datos.get("telefono") or "",
            "activo": datos.get("activo"),
            "codigo": datos.get("codigo"),
            "doc_tipo": datos.get("doc_tipo"),
            "doc_nro": datos.get("doc_nro"),
            "cond_iva": datos.get("cond_iva"),
            "email": datos.get("email"),
            "desde_fila": True,
        })
        self._aplicar_nativo(normalizado)

    def __str__(self) -> str:
        return self._nombre
