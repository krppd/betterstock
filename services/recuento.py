from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from sqlite3 import Connection
from typing import NamedTuple

from models.movimiento import Movimiento, MovimientoAjuste
from models.producto import Producto
from repositories.sqlite import lectura, transaccion_escritura
from services.excepciones import ErrorNegocio, ErrorValidacion
from services.gestor_stock import GestorStock
from utils import nucleo
from utils.formato import es_cantidad, redondear_cantidad

Conteos = Mapping[str, object]
ERROR_TOPE = "El stock actual no puede superar 999.999,999 unidades."
LIMITE_EXCLUSIVO = Decimal(str(Producto.STOCK_MAXIMO)) + Decimal("0.0005")


class CambioRecuento(NamedTuple):
    codigo: str
    nombre: str
    anterior: float
    contado: float
    diferencia: float


def normalizar_conteos(textos: list[str]) -> list[tuple[float | None, bool]]:
    limpios = [t.strip() for t in textos]
    valores = (nucleo.nativo.stock_conteos_en_milesimas(limpios)
               if nucleo.nativo else [None] * len(textos))
    resultado = []
    for texto, valor in zip(limpios, valores, strict=True):
        if valor is not None:
            resultado.append((valor / 1000, False))
        elif es_cantidad(texto):
            resultado.append((redondear_cantidad(texto), False))
        else:
            resultado.append((None, redondear_cantidad(texto) < 0))
    return resultado


def motivo_recuento(fecha: date) -> str:
    return f"Recuento {fecha.strftime('%d/%m/%Y')}"


class ServicioRecuento:
    def __init__(self, gestor_stock: GestorStock) -> None:
        self._gestor_stock = gestor_stock

    @contextmanager
    def _conexion(self, *, escritura: bool) -> Iterator[Connection]:
        abrir = transaccion_escritura if escritura else lectura
        base = self._gestor_stock.base
        try:
            with abrir(base) as db:
                yield db
        except ErrorValidacion:
            raise
        except ValueError as error:
            raise ErrorValidacion(str(error)) from error
        except Exception as error:
            raise ErrorNegocio("No se pudo completar el recuento. Revisá el stock.") from error

    def diferencia(self, producto: Producto, texto: str) -> float | None:
        if nucleo.nativo:
            return nucleo.nativo.stock_recuento_diferencia(producto.stock_actual, texto)
        try:
            contado = self._cantidad(producto.codigo, texto)
        except ErrorValidacion:
            return None
        return redondear_cantidad(contado - producto.stock_actual)

    def preparar(self, conteos: Conteos) -> list[CambioRecuento]:
        if not conteos:
            return []
        entradas = _entradas(conteos)
        with self._conexion(escritura=False) as db:
            if nucleo.nativo:
                return [CambioRecuento(*fila) for fila in
                        nucleo.nativo.stock_recuento_preparar(db, entradas)]
            return self._cambios(db, entradas)

    def aplicar_confirmados(self, cambios: list[CambioRecuento],
                            fecha: date | None = None) -> list[Movimiento]:
        return self.aplicar({c.codigo: c.contado for c in cambios}, fecha,
                            esperados={c.codigo: c.anterior for c in cambios})

    def aplicar(self, conteos: Conteos, fecha: date | None = None, *,
                esperados: dict[str, float] | None = None) -> list[Movimiento]:
        if not conteos:
            return []
        dia = fecha.date() if isinstance(fecha, datetime) else fecha or date.today()
        entradas = _entradas(conteos)
        with self._conexion(escritura=True) as db:
            if nucleo.nativo:
                filas = nucleo.nativo.stock_recuento_aplicar(db, entradas, dia, esperados)
                movimientos = [MovimientoAjuste(dia, codigo, cantidad, motivo, identificador)
                               for identificador, codigo, cantidad, motivo in filas]
            else:
                cambios = self._cambios(db, entradas, esperados)
                motivo = motivo_recuento(dia)
                movimientos = [self._gestor_stock.registrar_ajuste(
                    c.codigo, c.contado, dia, motivo, conexion=db) for c in cambios]
        if movimientos:
            self._gestor_stock.repositorio_productos.notificar_cambios()
        return movimientos

    def _cambios(self, db: Connection, entradas: list[tuple[str, str]],
                 esperados: dict[str, float] | None = None) -> list[CambioRecuento]:
        vistos = set()
        cambios = []
        for codigo, texto in entradas:
            if not codigo:
                raise ErrorValidacion("El código del producto es obligatorio.")
            if codigo in vistos:
                raise ErrorValidacion(f"El código {codigo} está repetido en el recuento.")
            vistos.add(codigo)
            fila = self._gestor_stock.repositorio_productos.leer_stock(codigo, conexion=db)
            if fila is None:
                raise ErrorValidacion(f"No existe un producto con código {codigo}.")
            nombre, anterior = fila
            contado = self._cantidad(codigo, texto)
            if esperados is not None and esperados.get(codigo) != anterior:
                raise ErrorValidacion(
                    f"Cambió el stock del producto {codigo}. Revisá el recuento y volvé a confirmar.")
            if anterior != contado:
                cambios.append(CambioRecuento(codigo, nombre, anterior, contado,
                                              redondear_cantidad(contado - anterior)))
        return cambios

    @staticmethod
    def _cantidad(codigo: str, cantidad: str) -> float:
        try:
            numero = Decimal(str(cantidad).strip().replace(",", "."))
        except (InvalidOperation, ValueError, ArithmeticError) as error:
            raise ErrorValidacion(
                f"El conteo del producto {codigo} no es un número válido.") from error
        if not numero.is_finite():
            raise ErrorValidacion(f"El conteo del producto {codigo} no es un número válido.")
        if numero < 0:
            raise ErrorValidacion(f"El conteo del producto {codigo} no puede ser negativo.")
        if numero >= LIMITE_EXCLUSIVO:
            raise ErrorValidacion(ERROR_TOPE)
        return redondear_cantidad(numero)


def _entradas(conteos: Conteos) -> list[tuple[str, str]]:
    return [(str(codigo).strip(), str(contado).strip()) for codigo, contado in conteos.items()]
