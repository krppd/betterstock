from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, NamedTuple

from utils import nucleo

if TYPE_CHECKING:
    from models.venta import ItemVenta
    from models.venta_registrada import PagoVenta, RenglonVenta


class TotalesVenta(NamedTuple):
    subtotal: float
    descuento: float
    recargo: float
    total: float


def subtotal(precio: float, cantidad: float, descuento: float) -> float:
    return nucleo.nativo.venta_subtotal(precio, cantidad, descuento)


def iva_incluido(importe: float, alicuota: float) -> float:
    return nucleo.nativo.venta_iva_incluido(importe, alicuota)


def totales(renglones: Iterable[ItemVenta | RenglonVenta], descuento_global: float,
            recargo: float) -> TotalesVenta:
    lineas = [(r.precio_unitario, r.cantidad, r.descuento) for r in renglones]
    return TotalesVenta(*nucleo.nativo.venta_totales(lineas, descuento_global, recargo))


def validar_pagos(pagos: tuple[PagoVenta, ...], total: float) -> tuple[float, bool]:
    return nucleo.nativo.venta_validar_pagos([p.importe for p in pagos], total)


def efectivo(pagos: list[PagoVenta]) -> tuple[float, float]:
    if not pagos:
        return 0.0, 0.0
    return nucleo.nativo.venta_efectivo([(p.recibido, p.importe) for p in pagos])
