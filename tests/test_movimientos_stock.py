from contextlib import closing
from datetime import date
import sqlite3

import pytest

from models.medio_pago import METODO_EFECTIVO
from models.producto import Producto
from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from repositories.sqlite import conectar
from repositories.venta_repositorio import VentaRepositorio
from services.estadisticas_ventas import EstadisticasVentas
from services.excepciones import (
    ErrorNegocio,
    ErrorValidacion,
    LimiteStockError,
    ProductoNoEncontradoError,
)
from services.gestor_stock import GestorStock
from services.gestor_ventas import GestorVentas
from utils import nucleo

DIA = date.today()


def _armar(tmp_path):
    base = tmp_path / "movimientos.db"
    stock = GestorStock(
        ProductoRepositorio(base), MovimientoRepositorio(base), CategoriaRepositorio(base))
    ventas = GestorVentas(stock, EstadisticasVentas(VentaRepositorio(base)))
    return base, stock, ventas


def _movimientos(base):
    with closing(sqlite3.connect(base)) as db:
        return db.execute(
            "SELECT fecha, codigo_producto, tipo, cantidad, motivo FROM movimientos"
            " ORDER BY id_movimiento").fetchall()


def test_cobro_y_anulacion_conservan_saldos_metadatos_y_movimientos(motor, tmp_path):
    base, stock, ventas = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    stock.guardar_producto(Producto("B", "Pan", precio_venta=20, stock_actual=1.25))
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("UPDATE productos SET promo_cantidad=4, promo_precio=0.5")
    ventas.agregar_producto("A", 1.5)
    ventas.agregar_producto("B", .25)

    venta = ventas.cobrar(DIA, medio_pago=METODO_EFECTIVO)

    with closing(sqlite3.connect(base)) as db:
        assert db.execute(
            "SELECT codigo, stock_actual, promo_cantidad, promo_precio"
            " FROM productos ORDER BY codigo").fetchall() == [
                ("A", 3.5, 4, 0.5), ("B", 1.0, 4, 0.5)]
    assert _movimientos(base) == [
        (DIA.isoformat(), "A", "Salida", 1.5, "Venta en Caja"),
        (DIA.isoformat(), "B", "Salida", 0.25, "Venta en Caja"),
    ]

    assert ventas.anular(venta.referencia, DIA, "Prueba") == []

    with closing(sqlite3.connect(base)) as db:
        assert db.execute(
            "SELECT codigo, stock_actual FROM productos ORDER BY codigo").fetchall() == [
                ("A", 5.0), ("B", 1.25)]
    assert _movimientos(base)[2:] == [
        (DIA.isoformat(), "A", "Entrada", 1.5, f"Anulación {venta.identificador}: Prueba"),
        (DIA.isoformat(), "B", "Entrada", 0.25, f"Anulación {venta.identificador}: Prueba"),
    ]


def test_anular_omite_faltantes_y_revierte_el_resto(motor, tmp_path):
    base, stock, ventas = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=4))
    stock.guardar_producto(Producto("B", "Pan", precio_venta=20, stock_actual=4))
    ventas.agregar_producto("A")
    ventas.agregar_producto("B", 2)
    venta = ventas.cobrar(DIA, medio_pago=METODO_EFECTIVO)
    stock.eliminar_producto("A")

    faltantes = ventas.anular(venta.referencia, DIA)

    assert faltantes == ["A"]
    assert stock.buscar_producto("B").stock_actual == 4
    assert [fila[1:4] for fila in _movimientos(base)] == [
        ("A", "Salida", 1), ("B", "Salida", 2), ("B", "Entrada", 2)]
    assert VentaRepositorio(base).buscar(venta.referencia).anulada


def test_entrada_que_supera_el_tope_revierte_toda_la_anulacion(motor, tmp_path):
    base, stock, ventas = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=2))
    stock.guardar_producto(Producto("B", "Pan", precio_venta=20, stock_actual=2))
    ventas.agregar_producto("A")
    ventas.agregar_producto("B")
    venta = ventas.cobrar(DIA, medio_pago=METODO_EFECTIVO)
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("UPDATE productos SET stock_actual=999999.999 WHERE codigo='B'")
    antes = _movimientos(base)

    with pytest.raises(ErrorValidacion, match="999.999,999"):
        ventas.anular(venta.referencia, DIA)

    assert stock.buscar_producto("A").stock_actual == 1
    assert stock.buscar_producto("B").stock_actual == 999999.999
    assert not VentaRepositorio(base).buscar(venta.referencia).anulada
    assert _movimientos(base) == antes


def test_cobro_revalida_saldos_heredados_como_el_camino_python(motor, tmp_path):
    base, stock, ventas = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    stock.guardar_producto(Producto("B", "Pan", precio_venta=20, stock_actual=5))
    ventas.agregar_producto("A", 1.5)
    ventas.agregar_producto("B")
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("UPDATE productos SET stock_actual=? WHERE codigo='A'", (sqlite3.Binary(b"12"),))
        db.execute("UPDATE productos SET stock_actual='١.٥' WHERE codigo='B'")
    antes = _movimientos(base)

    with pytest.raises(LimiteStockError):
        ventas.cobrar(DIA, medio_pago=METODO_EFECTIVO)

    assert _movimientos(base) == antes
    ventas.nueva_venta()
    stock.eliminar_producto("A")
    ventas.agregar_producto("B")
    venta = ventas.cobrar(DIA, medio_pago=METODO_EFECTIVO)
    assert venta.total == 20
    with closing(sqlite3.connect(base)) as db:
        assert db.execute("SELECT stock_actual FROM productos WHERE codigo='B'").fetchone() == (0.5,)
    assert _movimientos(base)[-1][1:4] == ("B", "Salida", 1.0)


def test_el_lote_rechaza_tipos_y_cantidades_sin_escribir(motor, tmp_path):
    base, stock, _ = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    if motor == "rust":
        with pytest.raises(ErrorValidacion, match="mayor a 0"):
            stock.aplicar_movimientos_venta("Salida", [("A", 0)], DIA, "Prueba")
        with pytest.raises(ErrorValidacion, match="Tipo de movimiento desconocido: 'Otro'"):
            stock.aplicar_movimientos_venta("Otro", [("A", 1)], DIA, "Prueba")
    else:
        with closing(conectar(base)) as db:
            db.execute("BEGIN IMMEDIATE")
            with pytest.raises(ErrorValidacion, match="mayor a 0"):
                stock.aplicar_movimientos_venta("Salida", [("A", 0)], DIA, "Prueba", conexion=db)
            with pytest.raises(ErrorValidacion, match="Tipo de movimiento desconocido: 'Otro'"):
                stock.aplicar_movimientos_venta("Otro", [("A", 1)], DIA, "Prueba", conexion=db)
            db.rollback()
    assert stock.buscar_producto("A").stock_actual == 5
    assert _movimientos(base) == []


def test_el_lote_exige_una_transaccion_activa(motor, tmp_path):
    base, stock, _ = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    with closing(conectar(base)) as db:
        with pytest.raises(ErrorNegocio, match="transacción"):
            stock.aplicar_movimientos_venta("Salida", [("A", 1)], DIA, "Prueba", conexion=db)
        assert not db.in_transaction
    if motor == "rust":
        assert stock.aplicar_movimientos_venta("Salida", [("A", 1)], DIA, "Prueba")[0]


def test_el_lote_devuelve_ids_y_faltantes_y_solo_cambia_al_confirmar(motor, tmp_path):
    base, stock, _ = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    stock.guardar_producto(Producto("B", "Pan", precio_venta=20, stock_actual=2))
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("UPDATE productos SET promo_cantidad=4, promo_precio=0.5")
    if motor == "rust":
        ids, faltantes = stock.aplicar_movimientos_venta(
            "Salida", [("A", 1.25), ("Z", 1), ("B", .5)], DIA, "Prueba",
            continuar_faltantes=True)
        assert len(ids) == 2 and len(set(ids)) == 2 and faltantes == ["Z"]
        with closing(sqlite3.connect(base)) as db:
            assert [tuple(f) for f in db.execute(
                "SELECT codigo, stock_actual, promo_cantidad, promo_precio"
                " FROM productos ORDER BY codigo")] == [
                    ("A", 3.75, 4, 0.5), ("B", 1.5, 4, 0.5)]
            assert [tuple(f) for f in db.execute(
                "SELECT fecha, codigo_producto, tipo, cantidad, motivo"
                " FROM movimientos ORDER BY id_movimiento")] == [
                    (DIA.isoformat(), "A", "Salida", 1.25, "Prueba"),
                    (DIA.isoformat(), "B", "Salida", 0.5, "Prueba")]
        return
    with closing(conectar(base)) as db:
        db.execute("BEGIN IMMEDIATE")
        ids, faltantes = stock.aplicar_movimientos_venta(
            "Salida", [("A", 1.25), ("Z", 1), ("B", .5)], DIA, "Prueba",
            conexion=db, continuar_faltantes=True)
        assert len(ids) == 2 and len(set(ids)) == 2 and faltantes == ["Z"]
        assert [tuple(f) for f in db.execute(
            "SELECT codigo, stock_actual, promo_cantidad, promo_precio"
            " FROM productos ORDER BY codigo")] == [
                ("A", 3.75, 4, 0.5), ("B", 1.5, 4, 0.5)]
        assert [tuple(f) for f in db.execute(
            "SELECT fecha, codigo_producto, tipo, cantidad, motivo"
            " FROM movimientos ORDER BY id_movimiento")] == [
                (DIA.isoformat(), "A", "Salida", 1.25, "Prueba"),
                (DIA.isoformat(), "B", "Salida", 0.5, "Prueba")]
        db.rollback()
    with closing(sqlite3.connect(base)) as db:
        assert db.execute(
            "SELECT codigo, stock_actual FROM productos ORDER BY codigo").fetchall() == [
                ("A", 5.0), ("B", 2.0)]
        assert db.execute("SELECT COUNT(*) FROM movimientos").fetchone() == (0,)


@pytest.mark.parametrize("disparador", [
    "BEFORE UPDATE ON productos WHEN NEW.codigo='B' BEGIN SELECT RAISE(IGNORE); END",
    "BEFORE INSERT ON movimientos WHEN NEW.codigo_producto='B'"
    " BEGIN SELECT RAISE(ABORT,'prueba'); END",
])
def test_el_lote_revierte_todo_ante_un_fallo_de_sqlite(motor, tmp_path, disparador):
    base, stock, _ = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    stock.guardar_producto(Producto("B", "Pan", precio_venta=20, stock_actual=5))
    with closing(sqlite3.connect(base)) as db, db:
        db.execute(f"CREATE TRIGGER fallo {disparador}")
    if motor == "rust":
        with pytest.raises(ErrorNegocio, match="No se pudo guardar el movimiento"):
            stock.aplicar_movimientos_venta(
                "Salida", [("A", 1), ("B", 1)], DIA, "Prueba")
    else:
        with closing(conectar(base)) as db:
            db.execute("BEGIN IMMEDIATE")
            with pytest.raises(ErrorNegocio, match="No se pudo guardar el movimiento"):
                stock.aplicar_movimientos_venta(
                    "Salida", [("A", 1), ("B", 1)], DIA, "Prueba", conexion=db)
            db.rollback()
    with closing(sqlite3.connect(base)) as db:
        assert db.execute(
            "SELECT stock_actual FROM productos ORDER BY codigo").fetchall() == [(5,), (5,)]
        assert db.execute("SELECT COUNT(*) FROM movimientos").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM ventas").fetchone() == (0,)


def test_un_fallo_del_motor_no_reintenta_con_python(motor, tmp_path, monkeypatch):
    if motor != "rust":
        pytest.skip("el fallo se inyecta en el motor nativo")
    base, stock, ventas = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    ventas.agregar_producto("A")
    original = nucleo.nativo
    llamadas = []

    class Nativo:
        def __getattr__(self, nombre):
            return getattr(original, nombre)

        @staticmethod
        def venta_cobrar(*args):
            llamadas.append(args)
            raise RuntimeError("fallo inducido")

    def no_llamar(*_args, **_kwargs):
        raise AssertionError("no debe reintentar con el camino Python")

    monkeypatch.setattr(nucleo, "nativo", Nativo())
    monkeypatch.setattr(stock, "aplicar_movimientos_venta", no_llamar)

    with pytest.raises(ErrorNegocio, match="No se pudo completar el cobro"):
        ventas.cobrar(DIA, medio_pago=METODO_EFECTIVO)

    assert len(llamadas) == 1
    assert stock.buscar_producto("A").stock_actual == 5
    assert _movimientos(base) == []


def test_movimientos_y_ajustes_unitarios_conservan_saldos_y_errores(motor, tmp_path):
    base, stock, _ = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))

    entrada = stock.registrar_movimiento("Entrada", "A", 1.25, DIA, "Compra")
    salida = stock.registrar_movimiento("Salida", "A", 2, DIA, "Venta")
    ajuste = stock.registrar_ajuste("A", 2, DIA, "Conteo")

    assert (entrada.id_movimiento, salida.id_movimiento, ajuste.id_movimiento) == (1, 2, 3)
    assert stock.buscar_producto("A").stock_actual == 2.0
    assert [tuple(f[1:5]) for f in _movimientos(base)] == [
        ("A", "Entrada", 1.25, "Compra"),
        ("A", "Salida", 2.0, "Venta"),
        ("A", "Ajuste", 2.0, "Conteo"),
    ]
    with pytest.raises(ErrorValidacion, match="Tipo de movimiento desconocido: 'Otro'"):
        stock.registrar_movimiento("Otro", "A", 1, DIA)
    with pytest.raises(ProductoNoEncontradoError):
        stock.registrar_movimiento("Salida", "Z", 1, DIA)
    with pytest.raises(LimiteStockError):
        stock.registrar_movimiento("Salida", "A", 3, DIA)
    with pytest.raises(ErrorValidacion, match="999.999,999"):
        stock.registrar_ajuste("A", Producto.STOCK_MAXIMO + 1, DIA)
    assert stock.buscar_producto("A").stock_actual == 2.0
    assert len(_movimientos(base)) == 3


@pytest.mark.parametrize("cantidad", [float("nan"), float("inf"), float("-inf"), 1e30, -.0001])
def test_un_ajuste_invalido_no_pone_el_stock_en_cero(tmp_path, cantidad):
    base, stock, _ = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    avisos = []
    stock.repositorio_productos.observar_cambios(lambda: avisos.append(True))
    with pytest.raises(ErrorValidacion):
        stock.registrar_ajuste("A", cantidad, DIA)
    assert stock.buscar_producto("A").stock_actual == 5
    assert _movimientos(base) == []
    assert avisos == []


@pytest.mark.parametrize("saldo", ["ilegible", b"\xff", -5, 1e30, float("inf")])
def test_una_entrada_no_pisa_el_saldo_ilegible_ni_confirma_el_lote(tmp_path, saldo):
    base, stock, _ = _armar(tmp_path)
    for codigo in ("A", "B"):
        stock.guardar_producto(Producto(codigo, codigo, precio_venta=10, stock_actual=5))
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("UPDATE productos SET stock_actual = ? WHERE codigo = 'B'", (saldo,))
    with pytest.raises(ErrorValidacion, match="stock"):
        stock.aplicar_movimientos_venta("Entrada", [("A", 1), ("B", 1)], DIA, "Reintegro")
    assert _movimientos(base) == []
    with closing(sqlite3.connect(base)) as db:
        assert db.execute("SELECT stock_actual FROM productos ORDER BY codigo").fetchall() == [(5,), (saldo,)]


def test_un_error_de_lectura_no_permite_anular_como_si_faltara_el_producto(tmp_path):
    base, stock, ventas = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    ventas.agregar_producto("A")
    venta = ventas.cobrar(DIA, medio_pago=METODO_EFECTIVO)
    antes = _movimientos(base)
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("ALTER TABLE productos RENAME COLUMN stock_actual TO saldo")
    with pytest.raises(ErrorNegocio, match="stock"):
        ventas.anular(venta.referencia, DIA)
    assert not VentaRepositorio(base).buscar(venta.referencia).anulada
    assert _movimientos(base) == antes
    with closing(sqlite3.connect(base)) as db:
        assert db.execute("SELECT saldo FROM productos").fetchall() == [(4,)]


def test_un_error_al_leer_el_saldo_no_se_informa_como_producto_ausente(tmp_path):
    base, stock, _ = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("ALTER TABLE productos RENAME COLUMN stock_actual TO saldo")
    with pytest.raises(ErrorNegocio, match="stock") as fallo:
        stock.registrar_movimiento("Entrada", "A", 1, DIA)
    assert not isinstance(fallo.value, ProductoNoEncontradoError)
    assert _movimientos(base) == []


@pytest.mark.parametrize("disparador", [
    "BEFORE UPDATE ON productos WHEN NEW.codigo='A' BEGIN SELECT RAISE(IGNORE); END",
    "BEFORE INSERT ON movimientos WHEN NEW.codigo_producto='A'"
    " BEGIN SELECT RAISE(IGNORE); END",
])
def test_movimiento_unitario_revierte_ante_un_fallo_de_sqlite(motor, tmp_path, disparador):
    base, stock, _ = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    with closing(sqlite3.connect(base)) as db, db:
        db.execute(f"CREATE TRIGGER fallo {disparador}")
    with pytest.raises(ErrorNegocio, match="No se pudo guardar el movimiento"):
        stock.registrar_movimiento("Entrada", "A", 1, DIA, "Compra")
    assert stock.buscar_producto("A").stock_actual == 5
    assert _movimientos(base) == []


def test_un_fallo_del_motor_unitario_no_reintenta_con_python(motor, tmp_path, monkeypatch):
    if motor != "rust":
        pytest.skip("el fallo se inyecta en el motor nativo")
    base, stock, _ = _armar(tmp_path)
    stock.guardar_producto(Producto("A", "Agua", precio_venta=10, stock_actual=5))
    original = nucleo.nativo
    llamadas = []

    class Nativo:
        def __getattr__(self, nombre):
            return getattr(original, nombre)

        @staticmethod
        def stock_movimiento_registrar(*args):
            llamadas.append(args)
            raise RuntimeError("fallo inducido")

    monkeypatch.setattr(nucleo, "nativo", Nativo())
    with pytest.raises(RuntimeError, match="fallo inducido"):
        stock.registrar_movimiento("Entrada", "A", 1, DIA, "Compra")
    assert len(llamadas) == 1
    assert stock.buscar_producto("A").stock_actual == 5
    assert _movimientos(base) == []
