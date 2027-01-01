from __future__ import annotations

import logging
from datetime import date, datetime

from models.venta import ItemVenta, Venta
from models.venta_registrada import PagoVenta, RenglonVenta, VentaRegistrada
from repositories.sqlite import ruta_db
from services.estadisticas_ventas import EstadisticasVentas
from services.excepciones import (
    ErrorNegocio,
    ErrorValidacion,
    ProductoNoEncontradoError,
)
from services.gestor_stock import GestorStock
from services.plazo_anulacion import ConsultaCierres, PlazoAnulacion
from utils import nucleo

logger = logging.getLogger(__name__)


class GestorVentas:

    MOTIVO_VENTA = "Venta en Caja"

    def __init__(self, gestor_stock: GestorStock, estadisticas: EstadisticasVentas,
                 cierres: ConsultaCierres | None = None) -> None:
        self._gestor_stock = gestor_stock
        self._estadisticas = estadisticas
        self._plazo = PlazoAnulacion(cierres)
        self._venta = Venta()

    @property
    def venta(self) -> Venta:
        return self._venta

    def agregar_producto(self, codigo: str, cantidad: float = 1.0) -> ItemVenta:
        producto = self._gestor_stock.buscar_producto(codigo)
        if producto is None:
            raise ProductoNoEncontradoError(codigo)
        en_venta = self._venta.cantidad_de(codigo)
        cantidad = float(nucleo.nativo.venta_validar_agregado(
            producto.stock_actual, producto.nombre, en_venta, cantidad))
        item = self._venta.agregar_cantidad(producto, cantidad)
        if item.texto_ambiguo:
            logger.warning(
                "El producto %s tiene ';' o '|' en el código o el nombre: la venta se "
                "guarda igual en el detalle nuevo, pero conviene renombrarlo en el catálogo.",
                producto.codigo,
            )
        return item

    def interpretar_codigo(self, texto: str) -> tuple[str, float]:
        return tuple(nucleo.nativo.venta_interpretar_codigo(
            str(ruta_db(self._gestor_stock.base)), str(texto)))

    def agregar_comodin(self, descripcion: str, cantidad: float,
                        precio_unitario: float) -> ItemVenta:
        return self._venta.agregar_comodin(descripcion, cantidad, precio_unitario)

    def cobrar(self, fecha: date, monto_recibido: float = 0.0, medio_pago: str = "",
             datos_pago: str = "", usuario: str = "", cliente: str = "",
             pagos: tuple[PagoVenta, ...] = ()) -> VentaRegistrada:
        pagos = tuple(pagos)
        base = self._gestor_stock.base
        if base != self._estadisticas.base.resolve():
            raise ErrorNegocio("El stock y las ventas deben estar en la misma base.")
        dia = fecha.date() if isinstance(fecha, datetime) else fecha
        hora = datetime.now().strftime("%H:%M:%S")
        lineas = [
            (item.codigo, item.nombre, item.cantidad, item.precio_unitario,
             item.alicuota_iva, item.descuento)
            for item in self._venta.items
        ]
        datos_pagos = [
            (pago.medio, pago.importe, pago.datos, pago.recibido)
            for pago in pagos
        ]
        try:
            resultado = nucleo.nativo.venta_cobrar(
                str(ruta_db(base)),
                {
                    "fecha_iso": dia.isoformat(),
                    "hora": hora,
                    "lineas": lineas,
                    "descuento_global": self._venta.descuento_global,
                    "recargo": self._venta.recargo,
                    "usuario": usuario,
                    "cliente": cliente,
                    "medio_pago": medio_pago,
                    "datos_pago": datos_pago,
                    "monto_recibido": monto_recibido,
                    "pagos": datos_pagos,
                    "motivo": self.MOTIVO_VENTA,
                },
            )
        except ErrorNegocio:
            raise
        except ValueError as error:
            raise ErrorValidacion(str(error)) from error
        except Exception as error:
            logger.exception("Falló el cobro")
            raise ErrorNegocio(
                "No se pudo completar el cobro. Revisá la venta.") from error
        detalle = [
            RenglonVenta(
                item.codigo, item.nombre, item.cantidad, item.precio_unitario,
                item.alicuota_iva, item.descuento)
            for item in self._venta.items
        ]
        if pagos:
            comprobante = VentaRegistrada(
                fecha, hora, resultado["total"], detalle,
                descuento_global=resultado["descuento_global"],
                recargo=resultado["recargo"],
                usuario=resultado["usuario"], cliente=resultado["cliente"],
                pagos=pagos,
            )
        else:
            comprobante = VentaRegistrada(
                fecha, hora, resultado["total"], detalle,
                descuento_global=resultado["descuento_global"],
                recargo=resultado["recargo"],
                monto_recibido=resultado["monto_recibido"],
                vuelto=resultado["vuelto"], estado=resultado["estado"],
                medio_pago=resultado["medio_pago"],
                datos_pago=resultado["datos_pago"],
                usuario=resultado["usuario"], cliente=resultado["cliente"],
            )
        comprobante.id_venta = resultado["id_venta"]
        if resultado["hubo_salidas"]:
            self._gestor_stock.repositorio_productos.notificar_cambios()
        return comprobante

    def anular(self, identificador: int | str, fecha: date, motivo: str = "") -> list[str]:
        base = self._gestor_stock.base
        if base != self._estadisticas.base.resolve():
            raise ErrorNegocio("El stock y las ventas deben estar en la misma base.")
        dia = fecha.date() if isinstance(fecha, datetime) else fecha
        try:
            faltantes, hubo_entradas = nucleo.nativo.venta_anular(
                str(ruta_db(base)),
                str(identificador),
                dia.isoformat(),
                motivo,
                datetime.now().date().isoformat(),
            )
        except ErrorNegocio:
            raise
        except ValueError as error:
            raise ErrorValidacion(str(error)) from error
        except Exception as error:
            logger.exception("Falló la anulación")
            raise ErrorNegocio(
                "No se pudo completar la anulación. Revisá la venta.") from error
        if hubo_entradas:
            self._gestor_stock.repositorio_productos.notificar_cambios()
        return faltantes

    @property
    def base(self):
        return self._gestor_stock.base

    def anular_con_codigo(
        self, identificador: int | str, fecha: date, codigo: str, motivo: str = ""
    ) -> tuple[str, list[str]]:
        base = self._gestor_stock.base
        if base != self._estadisticas.base.resolve():
            raise ErrorNegocio("El stock y las ventas deben estar en la misma base.")
        dia = fecha.date() if isinstance(fecha, datetime) else fecha
        try:
            etiqueta, faltantes, hubo_entradas = nucleo.nativo.venta_anular_con_codigo(
                str(ruta_db(base)),
                str(identificador),
                dia.isoformat(),
                codigo or "",
                motivo or "",
                datetime.now().date().isoformat(),
            )
        except ErrorNegocio:
            raise
        except ValueError as error:
            raise ErrorValidacion(str(error)) from error
        except Exception as error:
            logger.exception("Falló la anulación")
            raise ErrorNegocio(
                "No se pudo completar la anulación. Revisá la venta.") from error
        if hubo_entradas:
            self._gestor_stock.repositorio_productos.notificar_cambios()
        return etiqueta, faltantes

    def motivo_bloqueo_anulacion(self, venta: VentaRegistrada) -> str:
        return self._plazo.motivo_bloqueo(venta, self._estadisticas.base)

    def nueva_venta(self) -> None:
        self._venta.vaciar()
