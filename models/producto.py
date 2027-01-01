from __future__ import annotations

import warnings
from datetime import date
from typing import Self

from models.calculos_venta import iva_incluido
from models.entidad import Entidad
from utils import nucleo
from utils.formato import cantidad_a_texto


class Producto(Entidad):
    COLUMNAS: tuple[str, ...] = (
        "codigo", "codigo_barras", "nombre", "categoria", "unidad_medida",
        "precio_costo", "precio_venta", "stock_actual", "stock_minimo",
        "alicuota_iva", "precio_oferta", "fecha_vencimiento",
    )

    ALICUOTA_POR_DEFECTO: float = 21.0
    PRECIO_MAXIMO: float = 99_999_999.99
    STOCK_MAXIMO: float = 999_999.999

    def __init__(
        self,
        codigo: str,
        nombre: str,
        categoria: str = "",
        unidad_medida: str = "",
        precio_costo: float = 0.0,
        precio_venta: float = 0.0,
        stock_actual: float = 0.0,
        stock_minimo: float = 0.0,
        alicuota_iva: float = ALICUOTA_POR_DEFECTO,
        precio_oferta: float = 0.0,
        fecha_vencimiento: date | None = None,
        codigo_barras: str = "",
    ) -> None:
        self._codigo = str(codigo)
        self.nombre = nombre
        self.categoria = categoria
        self.unidad_medida = unidad_medida
        self.precio_costo = precio_costo
        self.precio_venta = precio_venta
        self.stock_actual = stock_actual
        self.stock_minimo = stock_minimo
        self.alicuota_iva = alicuota_iva
        self.precio_oferta = precio_oferta
        self.fecha_vencimiento = fecha_vencimiento
        self.codigo_barras = codigo_barras

    @property
    def codigo(self) -> str:
        return self._codigo

    @property
    def identificador(self) -> str:
        return self._codigo

    @property
    def nombre(self) -> str:
        return self._nombre

    @nombre.setter
    def nombre(self, valor: str) -> None:
        self._nombre = str(valor)

    @property
    def categoria(self) -> str:
        return self._categoria

    @categoria.setter
    def categoria(self, valor: str) -> None:
        self._categoria = str(valor)

    @property
    def unidad_medida(self) -> str:
        return self._unidad_medida

    @unidad_medida.setter
    def unidad_medida(self, valor: str) -> None:
        self._unidad_medida = str(valor)

    @property
    def precio_costo(self) -> float:
        return self._precio_costo

    @precio_costo.setter
    def precio_costo(self, valor: float) -> None:
        self._precio_costo = self._validar_precio(float(valor), "El precio de costo")

    @property
    def precio_venta(self) -> float:
        return self._precio_venta

    @precio_venta.setter
    def precio_venta(self, valor: float) -> None:
        self._precio_venta = self._validar_precio(float(valor), "El precio de venta")

    @property
    def precio_oferta(self) -> float:
        return self._precio_oferta

    @precio_oferta.setter
    def precio_oferta(self, valor: float) -> None:
        self._precio_oferta = self._validar_precio(float(valor), "El precio de oferta")

    @property
    def fecha_vencimiento(self) -> date | None:
        return self._fecha_vencimiento

    @fecha_vencimiento.setter
    def fecha_vencimiento(self, valor: date | None) -> None:
        self._fecha_vencimiento = valor

    @property
    def codigo_barras(self) -> str:
        return self._codigo_barras

    @codigo_barras.setter
    def codigo_barras(self, valor: str) -> None:
        self._codigo_barras = str(valor or "").strip()

    def precio_vigente(self) -> float:
        return float(nucleo.nativo.producto_precio_vigente(self._precio_venta, self._precio_oferta)[0])

    def en_oferta(self) -> bool:
        return bool(nucleo.nativo.producto_precio_vigente(self._precio_venta, self._precio_oferta)[1])

    @property
    def stock_actual(self) -> float:
        return self._stock_actual

    @stock_actual.setter
    def stock_actual(self, valor: float) -> None:
        self._stock_actual = self.validar_stock_actual(valor)

    @classmethod
    def validar_stock_actual(cls, valor: float) -> float:
        return cls._validar_cantidad(float(valor), "El stock actual")

    @property
    def stock_minimo(self) -> float:
        return self._stock_minimo

    @stock_minimo.setter
    def stock_minimo(self, valor: float) -> None:
        self._stock_minimo = self._validar_cantidad(float(valor), "El stock mínimo")

    @property
    def alicuota_iva(self) -> float:
        return self._alicuota_iva

    @alicuota_iva.setter
    def alicuota_iva(self, valor: float) -> None:
        self._alicuota_iva = nucleo.nativo.producto_validar_alicuota(float(valor))

    def esta_en_stock_critico(self) -> bool:
        return self._stock_actual <= self._stock_minimo

    def validar(self) -> None:
        self._validar_precio(self._precio_costo, "El precio de costo")
        self._validar_precio(self._precio_venta, "El precio de venta")
        self._validar_precio(self._precio_oferta, "El precio de oferta")
        self.validar_stock_actual(self._stock_actual)
        self._validar_cantidad(self._stock_minimo, "El stock mínimo")

    def tiene_stock(self) -> bool:
        return self._stock_actual > 0

    def valor_stock(self) -> float:
        return self._precio_costo * self._stock_actual

    def iva_unitario(self) -> float:
        return iva_incluido(self._precio_venta, self._alicuota_iva)

    def to_dict(self) -> dict[str, str]:
        return {
            "codigo": self._codigo,
            "nombre": self._nombre,
            "categoria": self._categoria,
            "unidad_medida": self._unidad_medida,
            "precio_costo": str(self._precio_costo),
            "precio_venta": str(self._precio_venta),
            "stock_actual": cantidad_a_texto(self._stock_actual),
            "stock_minimo": cantidad_a_texto(self._stock_minimo),
            "alicuota_iva": str(self._alicuota_iva),
            "precio_oferta": str(self._precio_oferta),
            "codigo_barras": self._codigo_barras,
            "fecha_vencimiento": (
                self._fecha_vencimiento.isoformat()
                if self._fecha_vencimiento is not None else ""
            ),
        }

    @classmethod
    def from_dict(cls, datos: dict[str, str]) -> Self:
        producto = cls.__new__(cls)
        producto._cargar_fila(datos)
        return producto

    @classmethod
    def cantidad_desde_fila(cls, valor: object) -> float:
        return float(nucleo.nativo.producto_cantidad_fila(str(valor)))

    def _cargar_fila(self, datos: dict[str, str]) -> None:
        normalizado = nucleo.nativo.producto_desde_fila(datos)
        self._codigo = normalizado["codigo"]
        self._nombre = normalizado["nombre"]
        self._categoria = normalizado["categoria"]
        self._unidad_medida = normalizado["unidad_medida"]
        self._codigo_barras = normalizado["codigo_barras"]
        self._precio_costo = normalizado["precio_costo"]
        self._precio_venta = normalizado["precio_venta"]
        self._stock_actual = normalizado["stock_actual"]
        self._stock_minimo = normalizado["stock_minimo"]
        self._alicuota_iva = normalizado["alicuota_iva"]
        self._precio_oferta = normalizado["precio_oferta"]
        fecha = normalizado["fecha_vencimiento"]
        self._fecha_vencimiento = (
            date.fromisoformat(fecha) if fecha else None
        )
        for aviso in normalizado["avisos"]:
            warnings.warn(aviso, RuntimeWarning, stacklevel=2)

    @staticmethod
    def _validar_precio(valor: float, descripcion: str) -> float:
        return float(nucleo.nativo.producto_validar_precio(float(valor), descripcion))

    @staticmethod
    def _validar_cantidad(valor: float, descripcion: str) -> float:
        return float(nucleo.nativo.producto_validar_cantidad(float(valor), descripcion))

    def __str__(self) -> str:
        return f"{self._codigo} - {self._nombre}"
