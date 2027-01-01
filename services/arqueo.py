from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from models.caja_movimiento import CajaMovimiento
from models.cierre import ResumenMedios
from models.medio_pago import es_fiado
from models.venta_registrada import VentaRegistrada
from repositories.sqlite import ruta_db
from utils import nucleo

logger = logging.getLogger(__name__)


class Arqueo(NamedTuple):
    medios: ResumenMedios
    ventas_efectivo: float
    egresos: float
    ingresos: float
    devoluciones: float


def resumen_nativo(datos: dict) -> Arqueo:
    medios = ResumenMedios({
        medio: Decimal(cantidad).scaleb(-2)
        for medio, cantidad in datos["medios"].items()
    })
    efectivo = float(Decimal(datos["efectivo"]).scaleb(-2))
    return Arqueo(
        medios, efectivo, datos["egresos"], datos["ingresos"],
        datos["devoluciones"])


def devoluciones(base: Path, desde: date, hasta: date,
                 dentro: Callable[[date, str], bool] | None = None) -> list[tuple[float, str, list[float]]]:
    try:
        if dentro is None:
            filas, advertencia = nucleo.nativo.arqueo_devoluciones(
                str(ruta_db(base)), desde.isoformat(), hasta.isoformat(), None)
        else:
            detalle, advertencia = nucleo.nativo.arqueo_devoluciones_detalle(
                str(ruta_db(base)), desde.isoformat(), hasta.isoformat(), None)
            filas = [
                (total, medio, importes)
                for fecha, hora, total, medio, importes in detalle
                if dentro(date.fromisoformat(fecha), hora)
            ]
    except Exception as error:
        logger.warning(
            "No se pudieron leer las devoluciones para el arqueo: %s", error)
        return []
    if advertencia:
        logger.warning(
            "No se pudieron leer las devoluciones para el arqueo: %s",
            advertencia)
    return filas


def calcular(ventas: Iterable[VentaRegistrada], movimientos: Iterable[CajaMovimiento],
             reintegros: list[tuple[float, str, list[float]]], *, con_fondo: bool = False) -> Arqueo:
    pagos = []
    for venta in ventas:
        if not venta.pagos:
            pagos.append((venta.medio_pago or "sin_registrar", venta.total))
        else:
            pagos.extend((p.medio, p.importe) for p in venta.pagos if not es_fiado(p.medio))
    caja = [(m.tipo, m.importe, m.categoria.casefold(), m.concepto.casefold())
            for m in movimientos if not m.anulado]
    importes, efectivo, egresos, ingresos, total = nucleo.nativo.arqueo_calcular(
        pagos, caja, reintegros, con_fondo)
    medios = ResumenMedios({m: Decimal(c).scaleb(-2) for m, c in importes.items()})
    return Arqueo(medios, float(Decimal(efectivo).scaleb(-2)), egresos, ingresos, total)
