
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
    if nucleo.nativo:
        return nucleo.nativo.venta_subtotal(precio, cantidad, descuento)
    return precio * cantidad * (1 - descuento / 100)


def iva_incluido(importe: float, alicuota: float) -> float:
    if nucleo.nativo:
        return nucleo.nativo.venta_iva_incluido(importe, alicuota)
    if not alicuota:
        return 0.0
    return importe - importe / (1 + alicuota / 100)


def totales(renglones: Iterable[ItemVenta | RenglonVenta], descuento_global: float,
            recargo: float) -> TotalesVenta:
    if nucleo.nativo:
        lineas = [(r.precio_unitario, r.cantidad, r.descuento) for r in renglones]
        return TotalesVenta(*nucleo.nativo.venta_totales(lineas, descuento_global, recargo))
    importe = sum(r.subtotal for r in renglones)
    descuento = importe * descuento_global / 100
    adicional = (importe - descuento) * recargo / 100
    return TotalesVenta(importe, descuento, adicional, round(importe - descuento + adicional, 2))


def validar_pagos(pagos: tuple[PagoVenta, ...], total: float) -> tuple[float, bool]:
    if nucleo.nativo:
        return nucleo.nativo.venta_validar_pagos([p.importe for p in pagos], total)
    suma = round(sum(p.importe for p in pagos), 2)
    return suma, round(abs(suma - total), 2) <= 0.01


def efectivo(pagos: list[PagoVenta]) -> tuple[float, float]:
    if not pagos:
        return 0.0, 0.0
    if nucleo.nativo:
        return nucleo.nativo.venta_efectivo([(p.recibido, p.importe) for p in pagos])
    return round(sum(p.recibido for p in pagos), 2), round(sum(p.vuelto for p in pagos), 2)
