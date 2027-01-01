from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from heapq import nlargest
from pathlib import Path

from models.medio_pago import AVISO_CUENTA
from models.venta_registrada import PagoVenta, RenglonVenta, VentaRegistrada
from repositories.sqlite import ruta_db
from repositories.venta_repositorio import VentaRepositorio
from services.excepciones import ErrorValidacion
from utils import nucleo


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
        rango = nucleo.nativo.fecha_rango_mes(anio, mes)
        if rango is None:
            raise ValueError(f"Mes inválido: {mes}")
        return date.fromisoformat(rango[0]), date.fromisoformat(rango[1])

    @staticmethod
    def del_periodo_anterior(desde: date, hasta: date) -> tuple[date, date]:
        rango = nucleo.nativo.fecha_periodo_anterior(
            desde.isoformat(), hasta.isoformat())
        if rango is None:
            raise OverflowError("date value out of range")
        return date.fromisoformat(rango[0]), date.fromisoformat(rango[1])

    @staticmethod
    def ultimos_dias(dias: int, hoy: date | None = None) -> tuple[date, date]:
        fin = hoy or date.today()
        inicio = nucleo.nativo.fecha_restar_dias(fin.isoformat(), dias - 1)
        if inicio is None:
            raise OverflowError("date value out of range")
        return date.fromisoformat(inicio), fin

    def todo_el_historial(self, hoy: date | None = None) -> tuple[date, date]:
        fin = hoy or date.today()
        primera = nucleo.nativo.estadisticas_primera_fecha(
            str(ruta_db(self.base)))
        if primera is None:
            return fin, fin
        return date.fromisoformat(primera), fin

    def informe(self, desde: date, hasta: date) -> InformePeriodo:
        datos = nucleo.nativo.estadisticas_informe(
            str(ruta_db(self.base)), desde.isoformat(), hasta.isoformat())
        self._ventas.registrar_errores_lectura(datos["errores"])
        ventas = []
        for fila in datos["ventas"]:
            detalle = [RenglonVenta(*renglon) for renglon in fila["detalle"]]
            pagos = (tuple(PagoVenta(*pago) for pago in fila["pagos"])
                     if fila["pagos_explicitos"] else ())
            ventas.append(VentaRegistrada(
                date.fromisoformat(fila["fecha"]), fila["hora"], fila["total"],
                detalle, descuento_global=fila["descuento_global"],
                recargo=fila["recargo"], monto_recibido=fila["monto_recibido"],
                vuelto=fila["vuelto"], estado=fila["estado"],
                medio_pago=fila["medio_pago"], datos_pago=fila["datos_pago"],
                usuario=fila["usuario"], cliente=fila["cliente"],
                pagos=pagos, id_venta=fila["id"]))
        resumen = ResumenPeriodo(
            desde, hasta, datos["resumen"][0], *datos["resumen"][1:])
        productos = [ProductoVendido(*producto) for producto in datos["productos"]]
        return InformePeriodo(resumen, productos, ventas, datos["dias"])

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

    def registrar(self, venta: VentaRegistrada) -> int:
        if venta.requiere_cuenta:
            raise ErrorValidacion(AVISO_CUENTA)
        return self._ventas.agregar(venta)

    def errores_lectura(self) -> list[dict[str, str]]:
        return self._ventas.errores_lectura

    def buscar(self, identificador: int | str) -> VentaRegistrada | None:
        return self._ventas.buscar(identificador)

    def marcar_anulada(self, venta: VentaRegistrada) -> None:
        if venta.requiere_cuenta:
            raise ErrorValidacion(AVISO_CUENTA)
        self._ventas.marcar_anulada(venta.id_venta)
