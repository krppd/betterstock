from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import NamedTuple

from models.movimiento import MovimientoAjuste
from models.producto import Producto
from services.excepciones import ErrorNegocio, ErrorValidacion
from services.gestor_stock import GestorStock
from utils import nucleo

Conteos = Mapping[str, object]
ERROR_TOPE = "El stock actual no puede superar 999.999,999 unidades."


class CambioRecuento(NamedTuple):
    codigo: str
    nombre: str
    anterior: float
    contado: float
    diferencia: float


def normalizar_conteos(textos: list[str]) -> list[tuple[float | None, bool]]:
    limpios = [t.strip() for t in textos]
    return list(nucleo.nativo.stock_conteos_normalizar(limpios))


def motivo_recuento(fecha: date) -> str:
    return f"Recuento {fecha.strftime('%d/%m/%Y')}"


class ServicioRecuento:
    def __init__(self, gestor_stock: GestorStock) -> None:
        self._gestor_stock = gestor_stock

    def _nativo(self, funcion, *args):
        try:
            return funcion(*args)
        except ErrorValidacion:
            raise
        except ErrorNegocio:
            raise
        except ValueError as error:
            raise ErrorValidacion(str(error)) from error
        except Exception as error:
            raise ErrorNegocio(
                "No se pudo completar el recuento. Revisá el stock.") from error

    def diferencia(self, producto: Producto, texto: str) -> float | None:
        return nucleo.nativo.stock_recuento_diferencia(producto.stock_actual, texto)

    def preparar(self, conteos: Conteos) -> list[CambioRecuento]:
        if not conteos:
            return []
        entradas = _entradas(conteos)
        filas = self._nativo(
            nucleo.nativo.stock_recuento_preparar,
            str(self._gestor_stock.base), entradas,
        )
        return [CambioRecuento(*fila) for fila in filas]

    def aplicar_confirmados(self, cambios: list[CambioRecuento],
                            fecha: date | None = None) -> list[MovimientoAjuste]:
        return self._aplicar([(c.codigo, str(c.contado)) for c in cambios], fecha,
                             {c.codigo: c.anterior for c in cambios})

    def aplicar(self, conteos: Conteos, fecha: date | None = None, *,
                esperados: dict[str, float] | None = None) -> list[MovimientoAjuste]:
        return self._aplicar(_entradas(conteos), fecha, esperados)

    def _aplicar(self, entradas: list[tuple[str, str]], fecha: date | None,
                 esperados: dict[str, float] | None) -> list[MovimientoAjuste]:
        if not entradas:
            return []
        dia = fecha.date() if isinstance(fecha, datetime) else fecha or date.today()
        filas = self._nativo(
            nucleo.nativo.stock_recuento_aplicar,
            str(self._gestor_stock.base), entradas, dia.isoformat(), esperados,
        )
        movimientos = [MovimientoAjuste(dia, codigo, cantidad, motivo, identificador)
                       for identificador, codigo, cantidad, motivo in filas]
        if movimientos:
            self._gestor_stock.repositorio_productos.notificar_cambios()
        return movimientos


def _entradas(conteos: Conteos) -> list[tuple[str, str]]:
    return [(str(codigo).strip(), str(contado).strip()) for codigo, contado in conteos.items()]
