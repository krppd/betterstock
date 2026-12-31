from __future__ import annotations

import logging
from calendar import monthrange
from contextlib import closing
from dataclasses import dataclass
from datetime import date, timedelta
from heapq import nlargest
from itertools import groupby
from pathlib import Path
from sqlite3 import Connection

from models.medio_pago import AVISO_CUENTA
from models.venta_registrada import VentaRegistrada
from repositories.sqlite import conectar, ruta_db
from repositories.venta_repositorio import VentaRepositorio
from services.excepciones import ErrorValidacion
from utils import nucleo

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResumenPeriodo:
    desde: date
    hasta: date
    cantidad_ventas: int = 0
    unidades: float = 0.0
    total: float = 0.0
    ticket_promedio: float = 0.0
    devoluciones_total: float = 0.0

    @property
    def vacio(self) -> bool:
        return self.cantidad_ventas == 0


@dataclass(frozen=True)
class ProductoVendido:
    codigo: str
    nombre: str
    unidades: float = 0.0
    total: float = 0.0


@dataclass(frozen=True)
class InformePeriodo:
    resumen: ResumenPeriodo
    productos: list[ProductoVendido]
    ventas: list[VentaRegistrada]
    importes: dict[int, float]

    def total_por_dia(self) -> list[tuple[date, float]]:
        inicio, fin = self.resumen.desde.toordinal(), self.resumen.hasta.toordinal()
        return [(date.fromordinal(dia), self.importes.get(dia, 0.0))
                for dia in range(inicio, fin + 1)]

    def recientes(self, limite: int) -> list[VentaRegistrada]:
        return nlargest(limite, self.ventas, key=lambda v: (v.fecha, v.hora, v.id_venta or 0))


Devolucion = tuple[float, list[tuple[str, float, float]]]


def _devoluciones(db: Connection, desde: date, hasta: date) -> tuple[
        list[Devolucion], list[tuple[int, float]]]:
    rango = desde.isoformat(), hasta.isoformat()
    devueltas, por_dia = [], []
    try:
        filas = db.execute(
            "SELECT d.id, d.total, i.codigo_producto, i.cantidad, i.subtotal "
            "FROM devoluciones d LEFT JOIN devolucion_items i ON i.devolucion_id = d.id "
            "WHERE d.anulada = 0 AND d.fecha BETWEEN ? AND ? ORDER BY d.fecha, d.id, i.id",
            rango)
        for (_, importe), items in groupby(filas, key=lambda f: (f[0], f[1])):
            devueltas.append((float(importe), [
                (str(f[2]), float(f[3]), float(f[4])) for f in items if f[2] is not None]))
        for fecha, total in db.execute(
                "SELECT fecha, SUM(total) FROM devoluciones "
                "WHERE anulada = 0 AND fecha BETWEEN ? AND ? GROUP BY fecha", rango):
            try:
                por_dia.append((date.fromisoformat(fecha).toordinal(), float(total)))
            except ValueError:
                continue
    except Exception as error:
        logger.warning("No se pudieron leer las devoluciones para la estadística: %s", error)
    return devueltas, por_dia


def _calcular(desde: date, hasta: date, ventas: list[VentaRegistrada],
              devueltas: list[Devolucion], por_dia: list[tuple[int, float]]) -> InformePeriodo:
    if nucleo.nativo:
        filas = [
            (v.fecha.toordinal(), v.total, [
                (r.codigo, r.nombre, r.cantidad, r.precio_unitario, r.descuento)
                for r in v.detalle])
            for v in ventas if not v.anulada]
        datos, ranking, dias = nucleo.nativo.estadisticas_calcular(filas, devueltas, por_dia)
        return InformePeriodo(ResumenPeriodo(desde, hasta, *datos),
                              [ProductoVendido(*p) for p in ranking], ventas, dias)

    cantidad = 0
    unidades = total = devuelto = 0.0
    productos: dict[str, ProductoVendido] = {}
    dias = {}
    for venta in ventas:
        if venta.anulada:
            continue
        cantidad += 1
        unidades += venta.unidades
        total += venta.total
        dia = venta.fecha.toordinal()
        dias[dia] = dias.get(dia, 0.0) + venta.total
        for r in venta.detalle:
            anterior = productos.get(r.codigo)
            productos[r.codigo] = ProductoVendido(
                r.codigo, anterior.nombre if anterior else r.nombre,
                anterior.unidades + r.cantidad if anterior else r.cantidad,
                anterior.total + r.subtotal if anterior else r.subtotal)
    for importe, items in devueltas:
        total = max(0.0, round(total - importe, 2))
        devuelto += importe
        for codigo, cant, subtotal in items:
            unidades = max(0.0, round(unidades - cant, 4))
            if p := productos.get(codigo):
                productos[codigo] = ProductoVendido(
                    codigo, p.nombre, max(0.0, round(p.unidades - cant, 4)),
                    max(0.0, round(p.total - subtotal, 2)))
    for dia, importe in por_dia:
        dias[dia] = max(0.0, round(dias.get(dia, 0.0) - importe, 2))
    promedio = total / cantidad if cantidad else 0.0
    resumen = ResumenPeriodo(desde, hasta, cantidad, unidades, total, promedio, devuelto)
    ranking = sorted(productos.values(), key=lambda p: p.unidades, reverse=True)
    return InformePeriodo(resumen, ranking, ventas, dias)


class EstadisticasVentas:
    def __init__(self, ventas: VentaRepositorio) -> None:
        self._ventas = ventas

    def inicializar(self) -> None:
        self._ventas.inicializar()

    @property
    def base(self) -> Path:
        return ruta_db(self._ventas.ruta_archivo)

    @staticmethod
    def del_dia(dia: date) -> tuple[date, date]:
        return dia, dia

    @staticmethod
    def del_mes(anio: int, mes: int) -> tuple[date, date]:
        ultimo = monthrange(anio, mes)[1]
        return date(anio, mes, 1), date(anio, mes, ultimo)

    @staticmethod
    def del_periodo_anterior(desde: date, hasta: date) -> tuple[date, date]:
        dias = (hasta - desde).days + 1
        return desde - timedelta(days=dias), desde - timedelta(days=1)

    @staticmethod
    def ultimos_dias(dias: int, hoy: date | None = None) -> tuple[date, date]:
        fin = hoy or date.today()
        return fin - timedelta(days=dias - 1), fin

    def todo_el_historial(self, hoy: date | None = None) -> tuple[date, date]:
        fin = hoy or date.today()
        fechas = [venta.fecha for venta in self._ventas.listar() if not venta.anulada]
        if not fechas:
            return fin, fin
        return min(fechas), fin

    def informe(self, desde: date, hasta: date) -> InformePeriodo:
        with closing(conectar(self.base)) as db:
            db.execute("BEGIN")
            ventas = self._ventas.listar_rango(desde, hasta, conexion=db)
            devueltas, por_dia = _devoluciones(db, desde, hasta)
        return _calcular(desde, hasta, ventas, devueltas, por_dia)

    def resumen(self, desde: date, hasta: date) -> ResumenPeriodo:
        return self.informe(desde, hasta).resumen

    def mas_vendidos(self, desde: date, hasta: date, limite: int = 10) -> list[ProductoVendido]:
        return self.informe(desde, hasta).productos[:limite]

    def ventas_del_dia(self, dia: date) -> list[VentaRegistrada]:
        return self._ventas.del_dia(dia)

    def todas_las_ventas(self) -> list[VentaRegistrada]:
        return sorted(self._ventas.listar(), key=lambda v: (v.fecha, v.hora), reverse=True)

    def ventas_del_periodo(self, desde: date, hasta: date) -> list[VentaRegistrada]:
        ventas = self._ventas.listar_rango(desde, hasta)
        return sorted(ventas, key=lambda v: (v.fecha, v.hora), reverse=True)

    def total_por_dia(self, desde: date, hasta: date) -> list[tuple[date, float]]:
        return self.informe(desde, hasta).total_por_dia()

    def registrar(self, venta: VentaRegistrada, *, conexion: Connection | None = None) -> int:
        if venta.requiere_cuenta:
            raise ErrorValidacion(AVISO_CUENTA)
        return self._ventas.agregar(venta, conexion=conexion)

    def errores_lectura(self) -> list[dict[str, str]]:
        return self._ventas.errores_lectura

    def buscar(self, identificador: int | str, *,
               conexion: Connection | None = None) -> VentaRegistrada | None:
        return self._ventas.buscar(identificador, conexion=conexion)

    def marcar_anulada(self, venta: VentaRegistrada, *, conexion: Connection) -> None:
        if venta.requiere_cuenta:
            raise ErrorValidacion(AVISO_CUENTA)
        self._ventas.marcar_anulada(venta.id_venta, conexion=conexion)
