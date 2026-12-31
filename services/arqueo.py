
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from models.caja_movimiento import CajaMovimiento
from models.cierre import ResumenMedios
from models.medio_pago import METODO_EFECTIVO, METODO_MIXTO, es_efectivo, es_fiado
from models.venta_registrada import VentaRegistrada, leer_pagos
from repositories.sqlite import conectar
from utils import nucleo

logger = logging.getLogger(__name__)


class Arqueo(NamedTuple):
    medios: ResumenMedios
    ventas_efectivo: float
    egresos: float
    ingresos: float
    devoluciones: float


def devoluciones(base: Path, desde: date, hasta: date,
                 dentro: Callable[[date, str], bool] | None = None) -> list[tuple[float, str, list[float]]]:
    filas = []
    try:
        with closing(conectar(base)) as db:
            for fila in db.execute(
                "SELECT d.fecha, d.hora, d.total, v.medio_pago, v.pagos "
                "FROM devoluciones d JOIN ventas v ON v.id = d.venta_id "
                "WHERE d.anulada = 0 AND d.fecha BETWEEN ? AND ?",
                (desde.isoformat(), hasta.isoformat()),
            ):
                try:
                    if dentro and not dentro(date.fromisoformat(fila["fecha"]), fila["hora"]):
                        continue
                    medio = fila["medio_pago"] or ""
                    importes = []
                    if medio == METODO_MIXTO:
                        importes = [p.importe for p in leer_pagos(fila["pagos"]) if es_efectivo(p.medio)]
                    filas.append((float(fila["total"]), medio, importes))
                except (TypeError, ValueError):
                    if dentro is None:
                        raise
    except Exception as error:
        logger.warning("No se pudieron leer las devoluciones para el arqueo%s: %s",
                       " de turno" if dentro else "", error)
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
    if nucleo.nativo:
        importes, efectivo, egresos, ingresos, total = nucleo.nativo.arqueo_calcular(
            pagos, caja, reintegros, con_fondo)
        medios = ResumenMedios({m: Decimal(c).scaleb(-2) for m, c in importes.items()})
        return Arqueo(medios, float(Decimal(efectivo).scaleb(-2)), egresos, ingresos, total)

    medios = ResumenMedios()
    for medio, importe in pagos:
        medios.sumar_ingreso(medio, importe)
    efectivo = medios.efectivo
    egresos = ingresos = total = devuelto = 0.0
    for tipo, importe, categoria, concepto in caja:
        if tipo == CajaMovimiento.TIPO_EGRESO:
            egresos += importe
        elif tipo == CajaMovimiento.TIPO_INGRESO:
            if con_fondo and (categoria == "apertura" or "fondo" in concepto):
                continue
            ingresos += importe
    for importe, medio, importes in reintegros:
        total += importe
        if es_efectivo(medio):
            devuelto += importe
        elif medio == METODO_MIXTO:
            devuelto += min(importe, sum(importes))
    if egresos > 0:
        medios.restar_egreso(METODO_EFECTIVO, egresos)
    if ingresos > 0:
        medios.sumar_ingreso(METODO_EFECTIVO, ingresos)
    if devuelto > 0:
        medios.restar_egreso(METODO_EFECTIVO, devuelto)
    return Arqueo(medios, efectivo, egresos, ingresos, total)
