from __future__ import annotations

from models import calculos_venta
from models.producto import Producto
from utils import nucleo
from utils.formato import formatear_cantidad, formatear_dinero

PREFIJO_COMODIN = "COMODIN"

SEPARADORES_DETALLE = (";", "|")


def tiene_separadores_detalle(texto: str) -> bool:
    return bool(nucleo.nativo.venta_tiene_separadores(str(texto)))


def validar_texto_sin_separadores(texto: str, descripcion: str) -> str:
    return nucleo.nativo.venta_validar_texto_sin_separadores(
        str(texto), descripcion)


def es_codigo_comodin(codigo: str) -> bool:
    return str(codigo).startswith(f"{PREFIJO_COMODIN}-")


def validar_descripcion_comodin(descripcion: str) -> str:
    return nucleo.nativo.venta_validar_descripcion_comodin(str(descripcion))


def candidatos_de_cantidad(texto: str) -> list[tuple[str, float]]:
    return list(nucleo.nativo.venta_candidatos_cantidad(str(texto)))


class ItemVenta:
    def __init__(
        self,
        codigo: str,
        nombre: str,
        precio_unitario: float,
        cantidad: float = 1.0,
        alicuota_iva: float = Producto.ALICUOTA_POR_DEFECTO,
        descuento: float = 0.0,
        en_oferta: bool = False,
        es_comodin: bool = False,
    ) -> None:
        nucleo.nativo.venta_validar_item(
            precio_unitario, alicuota_iva, descuento)
        self._codigo = codigo
        self._nombre = nombre
        self._precio_unitario = precio_unitario
        self._alicuota_iva = alicuota_iva
        self._descuento = descuento
        self._en_oferta = en_oferta
        self._es_comodin = es_comodin or es_codigo_comodin(codigo)
        self._cantidad = 0.0
        self.cantidad = cantidad

    @property
    def codigo(self) -> str:
        return self._codigo

    @property
    def nombre(self) -> str:
        return self._nombre

    @property
    def precio_unitario(self) -> float:
        return self._precio_unitario

    @property
    def cantidad(self) -> float:
        return self._cantidad

    @cantidad.setter
    def cantidad(self, valor: float) -> None:
        self._cantidad = float(nucleo.nativo.venta_cantidad_item(valor))

    @property
    def subtotal(self) -> float:
        return calculos_venta.subtotal(self._precio_unitario, self._cantidad, self._descuento)

    @property
    def descuento(self) -> float:
        return self._descuento

    @property
    def en_oferta(self) -> bool:
        return self._en_oferta

    @property
    def es_comodin(self) -> bool:
        return self._es_comodin

    @property
    def texto_ambiguo(self) -> bool:
        return tiene_separadores_detalle(self._codigo) or tiene_separadores_detalle(self._nombre)

    @property
    def alicuota_iva(self) -> float:
        return self._alicuota_iva

    @property
    def iva(self) -> float:
        return calculos_venta.iva_incluido(self.subtotal, self._alicuota_iva)

    @property
    def neto(self) -> float:
        return self.subtotal - self.iva

    def aplicar_descuento(self, descuento: float) -> None:
        nucleo.nativo.venta_validar_descuento(float(descuento))
        self._descuento = float(descuento)

    def __str__(self) -> str:
        return (f"{formatear_cantidad(self._cantidad)} x {self._nombre}"
                f" = {formatear_dinero(self.subtotal)}")


class Venta:
    def __init__(self) -> None:
        self._items: dict[str, ItemVenta] = {}
        self._descuento_global = 0.0
        self._recargo = 0.0
        self._comodines = 0

    @staticmethod
    def _validar_porcentaje(valor: float, descripcion: str) -> float:
        return float(nucleo.nativo.venta_validar_porcentaje(float(valor), descripcion))

    @property
    def items(self) -> tuple[ItemVenta, ...]:
        return tuple(self._items.values())

    @property
    def descuento_global(self) -> float:
        return self._descuento_global

    @descuento_global.setter
    def descuento_global(self, valor: float) -> None:
        self._descuento_global = self._validar_porcentaje(float(valor), "El descuento global")

    @property
    def recargo(self) -> float:
        return self._recargo

    @recargo.setter
    def recargo(self, valor: float) -> None:
        self._recargo = self._validar_porcentaje(float(valor), "El recargo")

    @property
    def totales(self) -> calculos_venta.TotalesVenta:
        return calculos_venta.totales(self._items.values(), self._descuento_global, self._recargo)

    @property
    def subtotal(self) -> float:
        return self.totales.subtotal

    @property
    def monto_descuento_global(self) -> float:
        return self.totales.descuento

    @property
    def monto_recargo(self) -> float:
        return self.totales.recargo

    @property
    def total(self) -> float:
        return self.totales.total

    def esta_vacia(self) -> bool:
        return not self._items

    def cantidad_de(self, codigo: str) -> float:
        item = self._items.get(codigo)
        return item.cantidad if item else 0.0

    def agregar_unidad(self, producto: Producto) -> ItemVenta:
        return self.agregar_cantidad(producto, 1.0)

    def agregar_cantidad(self, producto: Producto, cantidad: float) -> ItemVenta:
        item = self._items.get(producto.codigo)
        if item is None:
            item = ItemVenta(producto.codigo, producto.nombre, producto.precio_vigente(),
                             cantidad=cantidad,
                             alicuota_iva=producto.alicuota_iva,
                             en_oferta=producto.en_oferta())
            self._items[producto.codigo] = item
        else:
            item.cantidad = nucleo.nativo.venta_cantidad_acumulada(item.cantidad, cantidad)
        return item

    def agregar_comodin(self, descripcion: str, cantidad: float,
                        precio_unitario: float) -> ItemVenta:
        nombre = validar_descripcion_comodin(descripcion)
        self._comodines += 1
        codigo = f"{PREFIJO_COMODIN}-{self._comodines}"
        item = ItemVenta(codigo, nombre, precio_unitario, cantidad=cantidad,
                         es_comodin=True)
        self._items[codigo] = item
        return item

    def vaciar(self) -> None:
        self._items.clear()
        self._descuento_global = 0.0
        self._recargo = 0.0
        self._comodines = 0

    def quitar(self, codigo: str, toda_linea: bool = False) -> None:
        item = self._items.get(codigo)
        if item is None:
            raise ValueError(f"El producto {codigo} no está en la venta.")
        restante = nucleo.nativo.venta_cantidad_restante(item.cantidad, toda_linea)
        if restante is None:
            del self._items[codigo]
        else:
            item.cantidad = restante

    def __len__(self) -> int:
        return len(self._items)

    def __str__(self) -> str:
        return f"Venta de {len(self._items)} producto(s) por {formatear_dinero(self.total)}"
