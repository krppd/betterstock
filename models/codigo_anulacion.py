from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from utils import nucleo

LARGO_CODIGO = 10
BYTES_SALT = 16
ITERACIONES = 100_000
ALGORITMO = "sha256"
FORMATO_FECHA = "%d/%m/%Y"


def generar_codigo() -> str:
    return nucleo.nativo.codigo_generar_numero()


def generar_salt() -> str:
    return nucleo.nativo.codigo_generar_sal()


def hashear_codigo(codigo: str, salt: str) -> str:
    return nucleo.nativo.codigo_hashear(codigo, salt)


@dataclass
class CodigoAnulacion:
    identificador: int
    etiqueta: str = ""
    hash_codigo: str = ""
    salt: str = ""
    creado: date = field(default_factory=date.today)
    activo: bool = True

    @property
    def fecha_texto(self) -> str:
        return self.creado.strftime(FORMATO_FECHA)

    @property
    def estado_texto(self) -> str:
        return "Activo" if self.activo else "Inactivo"

    def verificar(self, codigo: str) -> bool:
        return bool(nucleo.nativo.codigo_verificar(
            codigo or "", self.hash_codigo, self.salt, self.activo))
