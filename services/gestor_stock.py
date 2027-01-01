from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from sqlite3 import Connection
from typing import Iterable

from models.movimiento import Movimiento, MovimientoAjuste
from models.producto import Producto
from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio, datos_producto
from repositories.sqlite import ruta_db
from services.excepciones import ErrorNegocio
from utils import nucleo


class GestorStock:
    TODOS_LOS_TIPOS = "Todos"

    def __init__(
        self,
        productos: ProductoRepositorio,
        movimientos: MovimientoRepositorio,
        categorias: CategoriaRepositorio,
    ) -> None:
        """Crea el gestor a partir de los repositorios de productos, de movimientos y de categorías."""
        self._productos = productos
        self._movimientos = movimientos
        self._categorias = categorias

    def inicializar(self) -> None:
        self._productos.inicializar()
        self._movimientos.inicializar()
        self._categorias.inicializar()

    @property
    def repositorio_productos(self) -> ProductoRepositorio:
        return self._productos

    @property
    def base(self) -> Path:
        base = ruta_db(self._productos.ruta_archivo).resolve()
        if base != ruta_db(self._movimientos.ruta_archivo).resolve():
            raise ErrorNegocio("Los productos y los movimientos deben estar en la misma base.")
        return base

    def listar_productos(self) -> list[Producto]:
        return self._productos.listar()

    def buscar_producto(self, codigo: str) -> Producto | None:
        return self._productos.buscar(codigo)

    def buscar_productos(self, texto: str) -> list[Producto]:
        """Devuelve los productos cuyo código o nombre contienen ``texto`` (todos, si está vacío)."""
        return self._productos.buscar_por_texto(texto)

    def productos_por_codigo(self) -> dict[str, Producto]:
        return {p.codigo: p for p in self._productos.listar()}

    def guardar_producto(self, producto: Producto) -> None:
        nucleo.nativo.validar_producto(datos_producto(producto))
        self._productos.guardar(producto)

    def eliminar_producto(self, codigo: str) -> None:
        self._productos.eliminar(codigo)

    def productos_criticos(self) -> list[Producto]:
        return [Producto.from_dict(fila) for fila in nucleo.nativo.productos_criticos(
            str(ruta_db(self.base)))]

    def stock_valorizado(self) -> float:
        return float(nucleo.nativo.productos_stock_valorizado(
            str(ruta_db(self.base))))


    def listar_categorias(self) -> list[str]:
        """Devuelve los nombres de las categorías, en el orden en que se cargaron."""
        return [c.nombre for c in self._categorias.listar()]

    def agregar_categoria(self, nombre: str) -> str:
        """Da de alta una categoría y devuelve su nombre, ya sin espacios a los costados.

        Lanza ``ErrorValidacion`` si el nombre está vacío o si ya existe una categoría
        con ese nombre (sin distinguir mayúsculas de minúsculas).
        """
        return nucleo.nativo.categoria_agregar(
            str(ruta_db(self._categorias.ruta_archivo)), nombre)

    def registrar_movimiento(
        self, tipo: str, codigo_producto: str, cantidad: float, fecha: date, motivo: str = "",
        *, conexion: Connection | None = None,
    ) -> Movimiento:
        return self._registrar(tipo, codigo_producto, cantidad, fecha, motivo, conexion)

    def aplicar_movimientos_venta(
        self, tipo: str, movimientos: Iterable[tuple[str, float]], fecha: date, motivo: str = "",
        *, conexion: Connection | None = None, continuar_faltantes: bool = False,
    ) -> tuple[list[int], list[str]]:
        if conexion is not None:
            raise ErrorNegocio(
                "La operación nativa no comparte una transacción de Python.")
        datos = list(movimientos)
        dia = fecha.date() if isinstance(fecha, datetime) else fecha
        return nucleo.nativo.stock_movimientos_aplicar(
            str(ruta_db(self.base)), tipo, dia.isoformat(), str(motivo),
            datos, continuar_faltantes)

    def registrar_ajuste(
        self, codigo_producto: str, cantidad: float, fecha: date, motivo: str = "",
        *, conexion: Connection | None = None,
    ) -> Movimiento:
        return self._registrar(
            MovimientoAjuste.TIPO, codigo_producto, cantidad, fecha, motivo, conexion)

    def _registrar(self, tipo: str, codigo: str, cantidad: float, fecha: date,
                   motivo: str, conexion: Connection | None) -> Movimiento:
        if conexion is not None:
            raise ErrorNegocio(
                "La operación nativa no comparte una transacción de Python.")
        dia = fecha.date() if isinstance(fecha, datetime) else fecha
        identificador = nucleo.nativo.stock_movimiento_registrar(
            str(ruta_db(self.base)), tipo, codigo, float(cantidad),
            dia.isoformat(), motivo)
        movimiento = Movimiento.crear(
            tipo, fecha, codigo, cantidad, motivo, id_movimiento=identificador)
        self._productos.notificar_cambios()
        return movimiento

    def listar_movimientos_recientes(self, motivo: str = "") -> list[Movimiento]:
        """Devuelve los movimientos del más nuevo al más viejo.

        ``motivo`` filtra por coincidencia exacta o por prefijo si es MOTIVO_DEVOLUCION_PREFIJO.
        """
        filas = nucleo.nativo.movimiento_filtrar(
            str(ruta_db(self._movimientos.ruta_archivo)),
            None, None, None, motivo or "")
        movimientos: list[Movimiento] = []
        for fila in filas:
            try:
                movimientos.append(Movimiento.from_dict(fila))
            except ValueError:
                continue
        return movimientos

    def motivos_de_movimientos(self) -> list[str]:
        """Motivos registrados, sin repetir y ordenados alfabéticamente."""
        return list(nucleo.nativo.movimiento_motivos(
            str(ruta_db(self._movimientos.ruta_archivo))))

    def hay_devoluciones_en_movimientos(self) -> bool:
        return bool(nucleo.nativo.movimiento_hay_devoluciones(
            str(ruta_db(self._movimientos.ruta_archivo))))

    def filtrar_movimientos(
        self, desde: date, hasta: date, tipo: str = TODOS_LOS_TIPOS,
        motivo: str = "",
    ) -> list[Movimiento]:
        tipo_filtro = None if tipo == self.TODOS_LOS_TIPOS else tipo
        filas = nucleo.nativo.movimiento_filtrar(
            str(ruta_db(self._movimientos.ruta_archivo)),
            desde.isoformat(), hasta.isoformat(), tipo_filtro, motivo or "")
        movimientos: list[Movimiento] = []
        for fila in filas:
            try:
                movimientos.append(Movimiento.from_dict(fila))
            except ValueError:
                continue
        return movimientos
