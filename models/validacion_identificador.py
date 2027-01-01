from __future__ import annotations

from utils import nucleo


def normalizar_cuit(valor: str) -> str:
    return nucleo.nativo.identificador_normalizar_cuit(valor.strip())


def es_cuit_valido(valor: str) -> bool:
    return bool(nucleo.nativo.identificador_es_cuit_valido(valor.strip()))


def tipo_de_identificador(valor: str) -> str:
    return nucleo.nativo.identificador_tipo(valor.strip())
