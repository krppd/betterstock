from __future__ import annotations

from models.medio_pago import MEDIOS
from utils import nucleo

MEDIOS_DE_LA_EDICION: tuple[str, ...] = tuple(nucleo.nativo.venta_medios_admitidos())

MEDIOS_PARA_ELEGIR: tuple[tuple[str, str], ...] = tuple(
    (etiqueta, codigo) for etiqueta, codigo in MEDIOS if codigo in MEDIOS_DE_LA_EDICION
)
