from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from functools import cached_property

from models import calculos_venta, medio_pago
from models.entidad import Entidad
from models.venta import Venta
from utils import nucleo
from utils.formato import redondear_cantidad

FORMATO_FECHA = "%d/%m/%Y"

PREFIJO_DETALLE_JSON = "J1:"
SEPARADOR_FILA = "|"
SEPARADOR_CAMPO = ";"
PREFIJO_PAGOS_JSON = "P1:"


@dataclass(frozen=True)
class RenglonVenta:
    codigo: str
    nombre: str
    cantidad: float
    precio_unitario: float
    alicuota_iva: float = 21.0
    descuento: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "cantidad", redondear_cantidad(self.cantidad))

    @property
    def subtotal(self) -> float:
        return calculos_venta.subtotal(self.precio_unitario, self.cantidad, self.descuento)

    @property
    def iva(self) -> float:
        return calculos_venta.iva_incluido(self.subtotal, self.alicuota_iva)


@dataclass(frozen=True)
class PagoVenta:
    medio: str
    importe: float
    datos: str = ""
    recibido: float = 0.0

    def __post_init__(self) -> None:
        medio, importe, datos, recibido = nucleo.nativo.venta_pago_normalizar(
            str(self.medio), float(self.importe), str(self.datos),
            float(self.recibido or 0.0))
        object.__setattr__(self, "medio", medio)
        object.__setattr__(self, "importe", importe)
        object.__setattr__(self, "datos", datos)
        object.__setattr__(self, "recibido", recibido)

    @property
    def vuelto(self) -> float:
        return float(nucleo.nativo.venta_pago_vuelto(
            self.recibido, self.importe))


def requiere_cuenta(medio: str, pagos: tuple[PagoVenta, ...]) -> bool:
    return bool(nucleo.nativo.venta_requiere_cuenta(
        medio, [pago.medio for pago in pagos]))


def _serializar_pagos(pagos: tuple[PagoVenta, ...]) -> str:
    if not pagos:
        return ""
    return nucleo.nativo.venta_pagos_serializar([
        (pago.medio, pago.importe, pago.datos, pago.recibido)
        for pago in pagos
    ])


def leer_pagos(texto: str) -> tuple[PagoVenta, ...]:
    if not texto:
        return ()
    return tuple(PagoVenta(*pago) for pago in
                 nucleo.nativo.venta_pagos_parsear(texto))


def _serializar_detalle(renglones) -> str:
    return nucleo.nativo.venta_detalle_serializar([
        (renglon.codigo, renglon.nombre, renglon.cantidad,
         renglon.precio_unitario, renglon.alicuota_iva, renglon.descuento)
        for renglon in renglones
    ])


def leer_detalle(texto: str) -> list[RenglonVenta]:
    return [RenglonVenta(*renglon) for renglon in
            nucleo.nativo.venta_detalle_parsear(texto)]


class VentaRegistrada(Entidad):
    COLUMNAS = ("fecha", "hora", "total", "detalle", "descuento_global", "recargo",
                "monto_recibido", "vuelto", "estado", "medio_pago", "datos_pago",
                "usuario", "cliente", "pagos")

    ESTADO_ACTIVA = "activa"
    ESTADO_ANULADA = "anulada"

    def __init__(self, fecha: date, hora: str, total: float, detalle: list[RenglonVenta],
                 descuento_global: float = 0.0, recargo: float = 0.0,
                 monto_recibido: float = 0.0, vuelto: float = 0.0,
                 estado: str = ESTADO_ACTIVA, medio_pago: str = "",
                 datos_pago: str = "", usuario: str = "", cliente: str = "",
                 pagos: tuple[PagoVenta, ...] = (), *, id_venta: int | None = None) -> None:
        self.id_venta = id_venta
        self._fecha = fecha
        self._hora = hora
        self._total = total
        self._detalle = list(detalle)
        self._descuento_global = descuento_global
        self._recargo = recargo
        self._monto_recibido = monto_recibido
        self._vuelto = vuelto
        self._estado = estado
        self._medio_pago = medio_pago
        self._datos_pago = datos_pago
        self._usuario = usuario
        self._cliente = cliente.strip()
        self._requiere_cuenta = requiere_cuenta(medio_pago, pagos)
        self._pagos: tuple[PagoVenta, ...] = ()
        if pagos:
            self._pagos = tuple(pagos)
            self._aplicar_pagos()
        elif medio_pago:
            datos = nucleo.nativo.venta_pago_unico(
                medio_pago, total, datos_pago, monto_recibido)
            self._pagos = (PagoVenta(*datos),)

    def _aplicar_pagos(self) -> None:
        if not self._pagos:
            return
        medio, datos, recibido, vuelto = nucleo.nativo.venta_pagos_resumen([
            (pago.medio, pago.importe, pago.datos, pago.recibido)
            for pago in self._pagos
        ])
        self._medio_pago = medio
        self._datos_pago = datos
        self._monto_recibido = recibido
        self._vuelto = vuelto

    @property
    def pagos(self) -> tuple[PagoVenta, ...]:
        return self._pagos

    @property
    def requiere_cuenta(self) -> bool:
        return self._requiere_cuenta

    @property
    def cliente(self) -> str:
        return self._cliente

    @property
    def medio_pago(self) -> str:
        return self._medio_pago

    @property
    def datos_pago(self) -> str:
        return self._datos_pago

    @property
    def usuario(self) -> str:
        return self._usuario

    @property
    def medio_pago_texto(self) -> str:
        if len(self._pagos) > 1:
            return self.medios_texto
        return medio_pago.descripcion_de(self._medio_pago, self._datos_pago)

    @property
    def medios_texto(self) -> str:
        return " + ".join(
            medio_pago.descripcion_de(pago.medio, pago.datos)
            for pago in self._pagos
        )

    @property
    def estado(self) -> str:
        return self._estado

    @property
    def anulada(self) -> bool:
        return self._estado == self.ESTADO_ANULADA

    def anular(self) -> None:
        self._estado = self.ESTADO_ANULADA

    @property
    def monto_recibido(self) -> float:
        return self._monto_recibido

    @property
    def vuelto(self) -> float:
        return self._vuelto

    @classmethod
    def desde_venta(cls, venta: Venta, fecha: date, momento: datetime,
                    monto_recibido: float = 0.0, medio_pago: str = "",
                    datos_pago: str = "", usuario: str = "", cliente: str = "",
                    pagos: tuple[PagoVenta, ...] = ()) -> VentaRegistrada:
        detalle = [
            RenglonVenta(item.codigo, item.nombre, item.cantidad, item.precio_unitario,
                         item.alicuota_iva, item.descuento)
            for item in venta.items
        ]
        total = venta.total
        if pagos:
            return cls(fecha, momento.strftime("%H:%M:%S"), total, detalle,
                       descuento_global=venta.descuento_global, recargo=venta.recargo,
                       usuario=usuario, cliente=cliente, pagos=tuple(pagos))
        if not monto_recibido:
            monto_recibido = total
        vuelto = float(nucleo.nativo.venta_pago_vuelto(monto_recibido, total))
        return cls(fecha, momento.strftime("%H:%M:%S"), total, detalle,
                   descuento_global=venta.descuento_global, recargo=venta.recargo,
                   monto_recibido=monto_recibido,
                   vuelto=vuelto,
                   medio_pago=medio_pago, datos_pago=datos_pago, usuario=usuario,
                   cliente=cliente)

    @property
    def fecha(self) -> date:
        return self._fecha

    @property
    def hora(self) -> str:
        return self._hora

    @property
    def total(self) -> float:
        return self._total

    @property
    def detalle(self) -> list[RenglonVenta]:
        return list(self._detalle)

    @cached_property
    def _resumen_detalle(self) -> dict:
        renglones = [
            (r.codigo, r.nombre, r.cantidad, r.precio_unitario,
             r.alicuota_iva, r.descuento)
            for r in self._detalle
        ]
        return dict(nucleo.nativo.venta_registrada_resumen(
            renglones, self._descuento_global, self._recargo, self._total))

    @property
    def unidades(self) -> float:
        return self._resumen_detalle["unidades"]

    @property
    def descuento_global(self) -> float:
        return self._descuento_global

    @property
    def recargo(self) -> float:
        return self._recargo

    @property
    def subtotal_detalle(self) -> float:
        return self._resumen_detalle["subtotal_detalle"]

    @property
    def iva_detalle(self) -> float:
        return self._resumen_detalle["iva_detalle"]

    @property
    def monto_descuento_global(self) -> float:
        return self._resumen_detalle["monto_descuento_global"]

    @property
    def monto_recargo(self) -> float:
        return self._resumen_detalle["monto_recargo"]

    @property
    def alicuota_promedio(self) -> float:
        return self._resumen_detalle["alicuota_promedio"]

    @property
    def factor_total(self) -> float:
        return self._resumen_detalle["factor_total"]

    @property
    def iva_total(self) -> float:
        return self._resumen_detalle["iva_total"]

    @property
    def identificador(self) -> str:
        return f"{self._fecha.isoformat()} {self._hora}"

    @property
    def referencia(self) -> str:
        return str(self.id_venta) if self.id_venta is not None else self.identificador

    @property
    def fecha_texto(self) -> str:
        return self._fecha.strftime(FORMATO_FECHA)

    def to_dict(self) -> dict[str, str]:
        detalle = _serializar_detalle(self._detalle)
        return {
            "fecha": self.fecha_texto,
            "hora": self._hora,
            "total": f"{self._total:.2f}",
            "detalle": detalle,
            "descuento_global": f"{self._descuento_global:g}",
            "recargo": f"{self._recargo:g}",
            "monto_recibido": f"{self._monto_recibido:.2f}",
            "vuelto": f"{self._vuelto:.2f}",
            "estado": self._estado,
            "medio_pago": self._medio_pago,
            "datos_pago": self._datos_pago,
            "usuario": self._usuario,
            "cliente": self._cliente,
            "pagos": _serializar_pagos(self._pagos),
        }

    @classmethod
    def from_dict(cls, datos: dict[str, str]) -> VentaRegistrada:
        fecha = datetime.strptime(datos.get("fecha") or "", FORMATO_FECHA).date()
        return cls.desde_campos(fecha, datos)

    @classmethod
    def desde_campos(cls, fecha: date, datos: dict) -> VentaRegistrada:
        detalle = leer_detalle(datos.get("detalle") or "")
        return cls(
            fecha, datos.get("hora") or "", float(datos.get("total") or 0), detalle,
            descuento_global=float(datos.get("descuento_global") or 0),
            recargo=float(datos.get("recargo") or 0),
            monto_recibido=float(datos.get("monto_recibido") or 0),
            vuelto=float(datos.get("vuelto") or 0),
            estado=datos.get("estado") or cls.ESTADO_ACTIVA,
            medio_pago=datos.get("medio_pago") or "",
            datos_pago=datos.get("datos_pago") or "",
            usuario=datos.get("usuario") or "",
            cliente=datos.get("cliente") or "",
            pagos=leer_pagos(datos.get("pagos") or ""),
            id_venta=int(datos["id"]) if datos.get("id") else None,
        )
