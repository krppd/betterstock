from __future__ import annotations

from models.medio_pago import (
    MEDIOS,
    METODO_EFECTIVO,
    METODO_FIADO,
    METODO_MP,
    METODO_TRANSFERENCIA,
)

MEDIOS_DE_LA_EDICION: tuple[str, ...] = (
    METODO_EFECTIVO,
    METODO_MP,
    METODO_TRANSFERENCIA,
    METODO_FIADO,
)

MEDIOS_PARA_ELEGIR: tuple[tuple[str, str], ...] = tuple(
    (etiqueta, codigo) for etiqueta, codigo in MEDIOS if codigo in MEDIOS_DE_LA_EDICION
)