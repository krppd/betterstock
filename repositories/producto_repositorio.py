from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from config import DATA_DIR
from models.producto import Producto
from repositories.sqlite import ruta_db
from utils import nucleo

logger = logging.getLogger(__name__)


def datos_producto(producto: Producto) -> dict:
    return {
        "codigo": producto.codigo,
        "codigo_barras": producto.codigo_barras,
        "nombre": producto.nombre,
        "categoria": producto.categoria,
        "unidad_medida": producto.unidad_medida,
        "precio_costo": producto.precio_costo,
        "precio_venta": producto.precio_venta,
        "stock_actual": producto.stock_actual,
        "stock_minimo": producto.stock_minimo,
        "alicuota_iva": producto.alicuota_iva,
        "precio_oferta": producto.precio_oferta,
        "fecha_vencimiento": (
            producto.fecha_vencimiento.isoformat()
            if producto.fecha_vencimiento is not None else ""
        ),
    }


class ProductoRepositorio:
    def __init__(self, ruta_archivo: str | Path = DATA_DIR / "productos.csv") -> None:
        self._ruta_archivo = Path(ruta_archivo)
        self._observadores: list[Callable[[], None]] = []

    def observar_cambios(self, callback: Callable[[], None]) -> Callable[[], None]:
        """Registra un aviso posterior al commit; devuelve cómo dejar de recibirlo."""
        self._observadores.append(callback)

        def desconectar() -> None:
            if callback in self._observadores:
                self._observadores.remove(callback)

        return desconectar

    def notificar_cambios(self) -> None:
        for callback in tuple(self._observadores):
            try:
                callback()
            except Exception:
                logger.exception("No se pudo notificar un cambio de productos ya guardado")

    @property
    def ruta_archivo(self) -> Path:
        return self._ruta_archivo

    @property
    def columnas(self) -> tuple[str, ...]:
        return Producto.COLUMNAS

    def inicializar(self) -> None:
        nucleo.nativo.db_inicializar(str(ruta_db(self._ruta_archivo)))

    def listar(self) -> list[Producto]:
        return [Producto.from_dict(fila) for fila in nucleo.nativo.producto_listar(
            str(ruta_db(self._ruta_archivo)))]

    def buscar(self, codigo: str) -> Producto | None:
        fila = nucleo.nativo.producto_buscar(
            str(ruta_db(self._ruta_archivo)), codigo)
        return Producto.from_dict(fila) if fila is not None else None

    def buscar_por_texto(self, texto: str) -> list[Producto]:
        return [Producto.from_dict(fila) for fila in nucleo.nativo.producto_buscar_por_texto(
            str(ruta_db(self._ruta_archivo)), texto)]

    def guardar(self, producto: Producto) -> None:
        nucleo.nativo.producto_guardar(
            str(ruta_db(self._ruta_archivo)), datos_producto(producto))
        self.notificar_cambios()

    def eliminar(self, codigo: str) -> None:
        if nucleo.nativo.producto_eliminar(
                str(ruta_db(self._ruta_archivo)), codigo):
            self.notificar_cambios()

    def actualizar_precios(self, precios: dict[str, float]) -> None:
        if not precios:
            return
        nucleo.nativo.producto_actualizar_precios(
            str(ruta_db(self._ruta_archivo)), list(precios.items()))
