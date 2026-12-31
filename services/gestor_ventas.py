
from __future__ import annotations

import logging
import math
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from sqlite3 import Connection

from models.calculos_venta import validar_pagos
from models.medio_pago import AVISO_CUENTA
from models.movimiento import MovimientoEntrada, MovimientoSalida
from models.venta import ItemVenta, Venta, candidatos_de_cantidad, es_codigo_comodin
from models.venta_registrada import PagoVenta, VentaRegistrada, requiere_cuenta
from repositories.sqlite import transaccion_escritura
from services.estadisticas_ventas import EstadisticasVentas
from services.excepciones import (
    ErrorNegocio,
    ErrorValidacion,
    LimiteStockError,
    ProductoNoEncontradoError,
    SinStockError,
)
from services.gestor_stock import GestorStock
from services.plazo_anulacion import ConsultaCierres, PlazoAnulacion
from utils.formato import redondear_cantidad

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
        if not producto.tiene_stock():
            raise SinStockError(producto.nombre)
        cantidad = redondear_cantidad(cantidad)
        if cantidad <= 0:
            raise ErrorValidacion("La cantidad debe ser mayor a 0.")
        en_venta = redondear_cantidad(self._venta.cantidad_de(codigo))
        if redondear_cantidad(en_venta + cantidad) > redondear_cantidad(producto.stock_actual):
            raise LimiteStockError()
        item = self._venta.agregar_cantidad(producto, cantidad)
        if item.texto_ambiguo:
            logger.warning(
                "El producto %s tiene ';' o '|' en el código o el nombre: la venta se "
                "guarda igual en el detalle nuevo, pero conviene renombrarlo en el catálogo.",
                producto.codigo,
            )
        return item

    def interpretar_codigo(self, texto: str) -> tuple[str, float]:
        candidatos = candidatos_de_cantidad(texto)
        if len(candidatos) == 1:
            return candidatos[0]
        existentes = [
            candidato for candidato in candidatos
            if self._gestor_stock.buscar_producto(candidato[0]) is not None
        ]
        if not existentes:
            return candidatos[0]
        existentes.sort(key=lambda candidato: len(candidato[0]), reverse=True)
        return existentes[0]

    def agregar_comodin(self, descripcion: str, cantidad: float,
                        precio_unitario: float) -> ItemVenta:
        return self._venta.agregar_comodin(descripcion, cantidad, precio_unitario)

    @contextmanager
    def _transaccion(self, operacion: str) -> Iterator[Connection]:
        try:
            base = self._gestor_stock.base
            if base != self._estadisticas.base.resolve():
                raise ErrorNegocio("El stock y las ventas deben estar en la misma base.")
            with transaccion_escritura(base) as conexion:
                yield conexion
        except ErrorNegocio:
            raise
        except ValueError as error:
            raise ErrorValidacion(str(error)) from error
        except Exception as error:
            logger.exception("Falló %s", operacion)
            raise ErrorNegocio(f"No se pudo completar {operacion}. Revisá la venta.") from error

    def cobrar(self, fecha: date, monto_recibido: float = 0.0, medio_pago: str = "",
             datos_pago: str = "", usuario: str = "", cliente: str = "",
             pagos: tuple[PagoVenta, ...] = ()) -> VentaRegistrada:
        if self._venta.esta_vacia():
            raise ErrorValidacion("No hay productos en la lista de venta.")
        pagos = tuple(pagos)
        if requiere_cuenta(medio_pago, pagos):
            raise ErrorValidacion(AVISO_CUENTA)
        total_cobrar = self._venta.total
        if not math.isfinite(total_cobrar) or not math.isfinite(monto_recibido):
            raise ErrorValidacion("El monto del cobro no es válido.")
        if pagos:
            self._validar_pagos(pagos, total_cobrar)
            monto_recibido = 0.0
            medio_pago = ""
            datos_pago = ""
        elif monto_recibido and monto_recibido < total_cobrar:
            raise ErrorValidacion("El monto recibido es menor al total.")
        try:
            comprobante = VentaRegistrada.desde_venta(
                self._venta, fecha, datetime.now(), monto_recibido=monto_recibido or total_cobrar,
                medio_pago=medio_pago, datos_pago=datos_pago, usuario=usuario,
                cliente=cliente, pagos=pagos)
        except ValueError as error:
            raise ErrorValidacion(str(error)) from error

        salidas = [r for r in comprobante.detalle if not es_codigo_comodin(r.codigo)]
        with self._transaccion("el cobro") as conexion:
            self._gestor_stock.aplicar_movimientos_venta(
                MovimientoSalida.TIPO, [(r.codigo, r.cantidad) for r in salidas],
                fecha, self.MOTIVO_VENTA, conexion=conexion)
            id_venta = self._estadisticas.registrar(comprobante, conexion=conexion)
        comprobante.id_venta = id_venta
        if salidas:
            self._gestor_stock.repositorio_productos.notificar_cambios()
        return comprobante

    @staticmethod
    def _validar_pagos(pagos: tuple[PagoVenta, ...], total: float) -> None:
        suma, coincide = validar_pagos(pagos, total)
        if not coincide:
            raise ErrorValidacion(
                f"La suma de los pagos ({suma:.2f}) no coincide con el total"
                f" ({total:.2f}).")

    def anular(self, identificador: int | str, fecha: date, motivo: str = "") -> list[str]:
        faltantes: list[str] = []
        hubo_entradas = False
        with self._transaccion("la anulación") as conexion:
            comprobante = self._estadisticas.buscar(identificador, conexion=conexion)
            if comprobante is None:
                raise ErrorValidacion("No se encontró la venta indicada.")
            if comprobante.anulada:
                raise ErrorValidacion("La venta ya estaba anulada.")
            bloqueo = self.motivo_bloqueo_anulacion(comprobante)
            if bloqueo:
                raise ErrorValidacion(bloqueo)

            texto_anulacion = f"Anulación {comprobante.identificador}"
            if motivo.strip():
                texto_anulacion += f": {motivo.strip()}"
            entradas = [(r.codigo, r.cantidad) for r in comprobante.detalle
                        if not es_codigo_comodin(r.codigo)]
            ids, faltantes = self._gestor_stock.aplicar_movimientos_venta(
                MovimientoEntrada.TIPO, entradas, fecha, texto_anulacion,
                conexion=conexion, continuar_faltantes=True)
            hubo_entradas = bool(ids)
            self._estadisticas.marcar_anulada(comprobante, conexion=conexion)
        if hubo_entradas:
            self._gestor_stock.repositorio_productos.notificar_cambios()
        return faltantes

    def motivo_bloqueo_anulacion(self, venta: VentaRegistrada) -> str:
        if venta.requiere_cuenta:
            return AVISO_CUENTA
        return self._plazo.motivo_bloqueo(venta)

    def nueva_venta(self) -> None:
        self._venta.vaciar()
