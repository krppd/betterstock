from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
import sqlite3
from sqlite3 import Connection, Error as ErrorSQLite
from typing import Iterable

from models.movimiento import MOTIVO_DEVOLUCION_PREFIJO, Movimiento, MovimientoAjuste, MovimientoSalida
from models.categoria import Categoria
from models.producto import Producto
from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from repositories.sqlite import ruta_db, transaccion_escritura
from services.excepciones import ErrorNegocio, ErrorValidacion, LimiteStockError, ProductoNoEncontradoError
from utils import nucleo
from utils.formato import redondear_cantidad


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
        if not producto.codigo.strip() or not producto.nombre.strip():
            raise ErrorValidacion("El código y el nombre son obligatorios.")
        producto.validar()
        self._productos.guardar(producto)

    def eliminar_producto(self, codigo: str) -> None:
        self._productos.eliminar(codigo)

    def productos_criticos(self) -> list[Producto]:
        return [p for p in self._productos.listar() if p.esta_en_stock_critico()]

    def stock_valorizado(self) -> float:
        return sum(p.valor_stock() for p in self._productos.listar())


    def listar_categorias(self) -> list[str]:
        """Devuelve los nombres de las categorías, en el orden en que se cargaron."""
        return [c.nombre for c in self._categorias.listar()]

    def agregar_categoria(self, nombre: str) -> str:
        """Da de alta una categoría y devuelve su nombre, ya sin espacios a los costados.

        Lanza ``ErrorValidacion`` si el nombre está vacío o si ya existe una categoría
        con ese nombre (sin distinguir mayúsculas de minúsculas).
        """
        nombre = nombre.strip()
        if not nombre:
            raise ErrorValidacion("El nombre de la categoría es obligatorio.")
        if self._categorias.existe(nombre):
            raise ErrorValidacion(f"Ya existe una categoría llamada '{nombre}'.")
        self._categorias.agregar(Categoria(nombre))
        return nombre

    def registrar_movimiento(
        self, tipo: str, codigo_producto: str, cantidad: float, fecha: date, motivo: str = "",
        *, conexion: Connection | None = None,
    ) -> Movimiento:
        cantidad = redondear_cantidad(cantidad)
        if cantidad <= 0:
            raise ErrorValidacion("La cantidad debe ser mayor a 0.")
        return self._registrar(tipo, codigo_producto, cantidad, fecha, motivo, conexion)

    def aplicar_movimientos_venta(
        self, tipo: str, movimientos: Iterable[tuple[str, float]], fecha: date, motivo: str = "",
        *, conexion: Connection, continuar_faltantes: bool = False,
    ) -> tuple[list[int], list[str]]:
        if not conexion.in_transaction:
            raise ErrorNegocio("Se requiere una transacción de escritura activa.")
        datos = list(movimientos)
        if nucleo.nativo:
            dia = fecha.date() if isinstance(fecha, datetime) else fecha
            try:
                return nucleo.nativo.stock_movimientos_aplicar(
                    conexion, tipo, dia.isoformat(), str(motivo), datos, continuar_faltantes)
            except ValueError as error:
                raise ErrorValidacion(str(error)) from error
            except sqlite3.Error as error:
                raise ErrorNegocio("No se pudo guardar el movimiento de stock.") from error
        ids: list[int] = []
        faltantes: list[str] = []
        for codigo, cantidad in datos:
            try:
                movimiento = self.registrar_movimiento(
                    tipo, codigo, cantidad, fecha, motivo, conexion=conexion)
            except ProductoNoEncontradoError:
                if not continuar_faltantes:
                    raise
                faltantes.append(str(codigo))
            else:
                if movimiento.id_movimiento is not None:
                    ids.append(movimiento.id_movimiento)
        return ids, faltantes

    def registrar_ajuste(
        self, codigo_producto: str, cantidad: float, fecha: date, motivo: str = "",
        *, conexion: Connection | None = None,
    ) -> Movimiento:
        cantidad = redondear_cantidad(cantidad)
        if cantidad < 0:
            raise ErrorValidacion("La cantidad no puede ser negativa.")
        return self._registrar(MovimientoAjuste.TIPO, codigo_producto, cantidad, fecha, motivo, conexion)

    def _registrar(self, tipo: str, codigo: str, cantidad: float, fecha: date,
                   motivo: str, conexion: Connection | None) -> Movimiento:
        try:
            movimiento = Movimiento.crear(tipo, fecha, codigo, cantidad, motivo)
            if conexion is not None:
                if not conexion.in_transaction:
                    raise ErrorNegocio("Se requiere una transacción de escritura activa.")
                return self._aplicar_nativo(movimiento, conexion)
            with transaccion_escritura(self.base) as db:
                movimiento = self._aplicar_nativo(movimiento, db)
        except ValueError as error:
            raise ErrorValidacion(str(error)) from error
        except ErrorSQLite as error:
            raise ErrorNegocio("No se pudo guardar el movimiento de stock.") from error
        self._productos.notificar_cambios()
        return movimiento

    def _aplicar_nativo(self, movimiento: Movimiento, conexion: Connection) -> Movimiento:
        if nucleo.nativo:
            dia = movimiento.fecha.date() if isinstance(movimiento.fecha, datetime) else movimiento.fecha
            identificador = nucleo.nativo.stock_movimiento_registrar(
                conexion, movimiento.tipo, movimiento.codigo_producto,
                movimiento.cantidad, dia.isoformat(), movimiento.motivo)
            movimiento.asignar_id(identificador)
            return movimiento
        return self._aplicar(movimiento, conexion)

    def _aplicar(self, movimiento: Movimiento, conexion: Connection) -> Movimiento:
        codigo = movimiento.codigo_producto
        if isinstance(movimiento, MovimientoAjuste):
            saldo = movimiento.cantidad
        else:
            fila = self._productos.leer_stock(codigo, conexion=conexion)
            if fila is None:
                raise ProductoNoEncontradoError(codigo)
            _, actual = fila
            if isinstance(movimiento, MovimientoSalida) and movimiento.cantidad > actual:
                raise LimiteStockError()
            saldo = movimiento.aplicar_a(actual)
        self._productos.actualizar_stock(codigo, Producto.validar_stock_actual(saldo), conexion=conexion)
        return self._movimientos.agregar(movimiento, conexion=conexion)

    def listar_movimientos_recientes(self, motivo: str = "") -> list[Movimiento]:
        """Devuelve los movimientos del más nuevo al más viejo.

        ``motivo`` filtra por coincidencia exacta o por prefijo si es MOTIVO_DEVOLUCION_PREFIJO.
        """
        movimientos = list(reversed(self._movimientos.listar()))
        if motivo:
            if motivo == MOTIVO_DEVOLUCION_PREFIJO:
                movimientos = [
                    m for m in movimientos if m.motivo.startswith(MOTIVO_DEVOLUCION_PREFIJO)
                ]
            else:
                movimientos = [m for m in movimientos if m.motivo == motivo]
        return movimientos

    def motivos_de_movimientos(self) -> list[str]:
        """Motivos registrados, sin repetir y ordenados alfabéticamente."""
        return sorted({
            m.motivo
            for m in self._movimientos.listar()
            if m.motivo and not m.motivo.startswith(MOTIVO_DEVOLUCION_PREFIJO)
        })

    def hay_devoluciones_en_movimientos(self) -> bool:
        return any(
            m.motivo.startswith(MOTIVO_DEVOLUCION_PREFIJO)
            for m in self._movimientos.listar()
        )

    def filtrar_movimientos(
        self, desde: date, hasta: date, tipo: str = TODOS_LOS_TIPOS,
        motivo: str = "",
    ) -> list[Movimiento]:
        return [
            m for m in self.listar_movimientos_recientes(motivo)
            if desde <= m.fecha <= hasta and (tipo == self.TODOS_LOS_TIPOS or m.tipo == tipo)
        ]
