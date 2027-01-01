from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
import sqlite3
from threading import Barrier
from types import SimpleNamespace

import pytest

from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from repositories.sqlite import conectar
from services.excepciones import ErrorNegocio, ErrorValidacion
from services.gestor_stock import GestorStock
from services.recuento import ServicioRecuento, normalizar_conteos
from utils import nucleo
from utils.formato import es_cantidad, redondear_cantidad
from views.ventana_recuento import VentanaRecuento


@pytest.fixture
def inventario(motor, tmp_path):
    base = tmp_path / "inventario #1.db"
    with closing(conectar(base)) as db, db:
        db.executemany(
            "INSERT INTO productos(codigo,nombre,stock_actual,promo_precio) VALUES (?,?,?,123)",
            [("A", "Agua", 10), ("B", "Bebida", 20), ("C", "Café", 5)])
    stock = GestorStock(ProductoRepositorio(base), MovimientoRepositorio(base),
                        CategoriaRepositorio(base))
    return stock, ServicioRecuento(stock)


def _estado(stock):
    with closing(sqlite3.connect(stock.base)) as db:
        return (db.execute("SELECT stock_actual, promo_precio FROM productos ORDER BY codigo").fetchall(),
                db.execute("SELECT * FROM movimientos ORDER BY id_movimiento").fetchall())


def test_previa_orden_diferencias_milesimas_y_ajustes(inventario):
    stock, servicio = inventario
    antes = _estado(stock)
    avisos = []
    stock.repositorio_productos.observar_cambios(lambda: avisos.append(_estado(stock)))
    entradas = {" C ": "١,٥", "A": Decimal("0.0005"), "B": "2e1"}
    cambios = servicio.preparar(entradas)
    assert cambios == [("C", "Café", 5, 1.5, -3.5), ("A", "Agua", 10, .001, -9.999)]
    assert _estado(stock) == antes and not avisos
    fecha = datetime(2024, 2, 29, 11, 0)
    ajustes = servicio.aplicar_confirmados(cambios, fecha)
    assert [a.to_dict() for a in ajustes] == [
        a.to_dict() for a in reversed(stock.listar_movimientos_recientes())]
    assert _estado(stock) == (
        [(.001, 123), (20, 123), (1.5, 123)],
        [(1, "2024-02-29", "C", "Ajuste", 1.5, "Recuento 29/02/2024"),
         (2, "2024-02-29", "A", "Ajuste", .001, "Recuento 29/02/2024")])
    assert servicio.aplicar(entradas) == []
    assert avisos == [_estado(stock)]


def test_validaciones_antes_de_escribir_y_tope_redondeado(inventario):
    stock, servicio = inventario
    antes = _estado(stock)
    for codigo, valor in [
        (" ", "10"), (" A ", "2"), ("Z", 0), ("B", "-0.0001"), ("B", "nan"),
        ("B", "Inf"), ("B", "sNaN"), ("B", ""), ("B", "1e300"), ("B", "999999.9995"),
    ]:
        if codigo == "B":
            assert servicio.diferencia(stock.buscar_producto(codigo), valor) is None
        entradas = {"A": "2", codigo: valor}
        with pytest.raises(ErrorValidacion) as previa:
            servicio.preparar(entradas)
        with pytest.raises(ErrorValidacion) as escritura:
            servicio.aplicar(entradas)
        assert str(previa.value) == str(escritura.value)
        assert _estado(stock) == antes
    assert servicio.aplicar({"B": "999999.9994999999999999"})[0].cantidad == 999999.999
    assert normalizar_conteos(["0,5", "1_2", "-1", "nan", "45e-3", ".0015"]) == [
        (.5, False), (12, False), (None, True), (None, False), (.045, False), (.002, False)]


@pytest.mark.parametrize("texto, esperado", [
    ("0,000499999999999999999999999999999", 0),
    ("0,000500000000000000000000000000001", .001),
    ("999999.999499999999999999999", 999999.999),
    ("1e-1002", 0),
    pytest.param("1." + "1" * 1200, 1.111, id="fraccion-larga"),
    ("1_2,3_4_5_5", 12.346),
    ("໑໒.໓໔໕໕", 12.346),
    ("\U0001fbf1.\U0001fbf5", 1.5),
    ("-0e10", 0),
])
def test_milesimas_coinciden_en_previa_y_confirmacion(inventario, texto, esperado):
    stock, servicio = inventario
    assert es_cantidad(texto)
    assert redondear_cantidad(texto) == esperado
    assert normalizar_conteos([texto]) == [(esperado, False)]
    cambios = servicio.preparar({"A": texto})
    assert cambios[0].contado == esperado
    assert stock.buscar_producto("A").stock_actual == 10
    ajuste, = servicio.aplicar_confirmados(cambios)
    assert ajuste.cantidad == esperado
    assert _estado(stock)[0][0] == (esperado, 123)


def test_error_real_de_lectura_no_se_confunde_con_codigo_inexistente(inventario):
    stock, servicio = inventario
    antes = _estado(stock)
    with closing(sqlite3.connect(stock.base)) as db, db:
        db.execute("ALTER TABLE productos RENAME COLUMN nombre TO descripcion")
    for operacion in (servicio.preparar, servicio.aplicar):
        with pytest.raises(ErrorNegocio) as fallo:
            operacion({"A": 1})
        assert isinstance(fallo.value.__cause__, sqlite3.OperationalError)
        assert _estado(stock) == antes


@pytest.mark.parametrize("valor, saldo", [
    (None, 0), (b"12", 0), ("١.٥", 1.5), ("2_500", 2500), ("1,5", 0),
    (-10, 0), (.0005, .001), (1e18, 1e18), (1e30, 0),
])
def test_stock_heredado_se_puede_corregir(inventario, valor, saldo):
    stock, servicio = inventario
    with closing(sqlite3.connect(stock.base)) as db, db:
        db.execute("UPDATE productos SET stock_actual=? WHERE codigo='A'", (valor,))
    cambio, = servicio.preparar({"A": "2"})
    assert cambio.anterior == saldo
    assert cambio.diferencia == 2 - saldo
    assert servicio.aplicar_confirmados([cambio])[0].cantidad == 2


@pytest.mark.parametrize("disparador", [
    "BEFORE INSERT ON movimientos WHEN NEW.codigo_producto='B' BEGIN SELECT RAISE(ABORT,'prueba');",
    "BEFORE INSERT ON movimientos WHEN NEW.codigo_producto='B' BEGIN SELECT RAISE(IGNORE);",
    "BEFORE UPDATE ON productos WHEN NEW.codigo='B' BEGIN SELECT RAISE(IGNORE);",
    "AFTER UPDATE ON productos WHEN NEW.codigo='A' BEGIN DELETE FROM productos WHERE codigo='B';",
])
def test_fallo_entre_ajustes_revierte_el_lote(inventario, disparador):
    stock, servicio = inventario
    avisos = []
    stock.repositorio_productos.observar_cambios(lambda: avisos.append(_estado(stock)))
    antes = _estado(stock)
    cambios = servicio.preparar({"A": "1", "B": "0"})
    with closing(sqlite3.connect(stock.base)) as db:
        db.execute(f"CREATE TRIGGER fallo {disparador} END")
    with pytest.raises(ErrorNegocio, match="No se pudo completar"):
        servicio.aplicar_confirmados(cambios)
    assert _estado(stock) == antes
    assert not avisos


def test_el_commit_fallido_revierte_todos_los_ajustes(inventario, fallar_al_confirmar):
    stock, servicio = inventario
    cambios = servicio.preparar({"A": 3, "B": 4})
    antes = _estado(stock)
    avisos = []
    stock.repositorio_productos.observar_cambios(lambda: avisos.append(_estado(stock)))
    fallar_al_confirmar(stock.base, "INSERT ON movimientos WHEN NEW.codigo_producto = 'B'")
    with pytest.raises(ErrorNegocio) as fallo:
        servicio.aplicar_confirmados(cambios)
    assert isinstance(fallo.value.__cause__, sqlite3.OperationalError)
    assert "FOREIGN KEY" in str(fallo.value.__cause__)
    assert _estado(stock) == antes
    assert not avisos


def test_dos_cajas_confirman_el_mismo_saldo_una_sola_vez(inventario):
    stock, servicio = inventario
    barrera = Barrier(2, timeout=10)

    def confirmar(n):
        cambios = servicio.preparar({"A": n})
        barrera.wait()
        try:
            return servicio.aplicar_confirmados(cambios)[0].cantidad
        except ErrorValidacion as error:
            assert "Cambió el stock" in str(error)
            return None

    with ThreadPoolExecutor(max_workers=2) as cajas:
        resultados = list(cajas.map(confirmar, [2, 3]))
    assert resultados.count(None) == 1
    ajuste, = stock.listar_movimientos_recientes()
    assert ajuste.cantidad in resultados
    assert stock.buscar_producto("A").stock_actual == ajuste.cantidad


def test_cambio_mientras_se_confirma_actualiza_sin_perder_conteos(inventario, monkeypatch):
    stock, _ = inventario
    vista = VentanaRecuento(stock)
    avisos = []

    def vender(*_):
        stock.registrar_movimiento("Salida", "B", 1, date.today())
        return True

    monkeypatch.setattr(vista, "confirmar", vender)
    monkeypatch.setattr(vista, "mostrar_advertencia", lambda _, msg: avisos.append(msg))
    vista.tabla.item(0, 3).setText("8")
    vista.tabla.item(1, 3).setText("11")
    vista.aplicar_recuento()
    assert len(avisos) == 1 and "Cambió el stock del producto B" in avisos[0]
    assert vista._conteos == {"A": "8", "B": "11"}
    assert vista.tabla.item(1, 2).text() == "19"
    assert vista.tabla.item(1, 4).text() == "-8"
    assert [m.tipo for m in stock.listar_movimientos_recientes()] == ["Salida"]


def test_aplica_solo_filas_incluidas_en_la_confirmacion(inventario):
    stock, servicio = inventario
    cambios = servicio.preparar({"A": "8", "B": "20"})
    stock.registrar_movimiento("Salida", "B", 1, date.today())
    assert [m.codigo_producto for m in servicio.aplicar_confirmados(cambios)] == ["A"]
    assert stock.buscar_producto("B").stock_actual == 19


@pytest.mark.parametrize("saldo", ["ilegible", b"\xff", -5, 1e30, float("inf")])
def test_no_confirma_si_el_saldo_se_dano_despues_de_la_previa(inventario, saldo):
    stock, servicio = inventario
    cambios = servicio.preparar({"A": 3, "B": 4})
    assert [c.anterior for c in cambios] == [10, 20]
    with closing(sqlite3.connect(stock.base)) as db, db:
        db.execute("UPDATE productos SET stock_actual = ? WHERE codigo = 'B'", (saldo,))
    antes = _estado(stock)
    with pytest.raises(ErrorValidacion, match="Cambió el stock del producto B"):
        servicio.aplicar_confirmados(cambios)
    assert _estado(stock) == antes


@pytest.mark.parametrize("segundo", [3, 7])
def test_confirmar_dos_conteos_del_mismo_codigo_no_elige_el_ultimo(inventario, segundo):
    stock, servicio = inventario
    cambios = servicio.preparar({"A": 3, "B": 4}) + servicio.preparar({"A": segundo})
    antes = _estado(stock)
    with pytest.raises(ErrorValidacion, match="repetido"):
        servicio.aplicar_confirmados(cambios)
    assert _estado(stock) == antes


def test_cancelar_con_filtro_y_agrupar_invalidos(inventario, monkeypatch):
    stock, _ = inventario
    vista = VentanaRecuento(stock)
    antes = _estado(stock)
    avisos, resumenes = [], []
    monkeypatch.setattr(vista, "confirmar", lambda _, msg: resumenes.append(msg) or False)
    monkeypatch.setattr(vista, "mostrar_advertencia", lambda _, msg: avisos.append(msg))
    for fila, valor in enumerate(["-1", "nan", "x"]):
        vista.tabla.item(fila, 3).setText(valor)
        assert vista.tabla.item(fila, 4).text() == "Inválido"
    vista.txtBuscar.setText("Agua")
    vista.aplicar_recuento()
    assert len(avisos) == 1 and "negativos: A" in avisos[0] and "válidos: B, C" in avisos[0]
    assert not resumenes
    vista.txtBuscar.clear()
    for fila, valor in enumerate(["0", "4", "5"]):
        vista.tabla.item(fila, 3).setText(valor)
    vista.txtBuscar.setText("Agua")
    vista.aplicar_recuento()
    assert "2 productos" in resumenes[0] and "Bebida" in resumenes[0]
    assert vista._conteos == {"A": "0", "B": "4", "C": "5"}
    assert _estado(stock) == antes


def test_previa_solo_lectura_y_fallo_del_nucleo_sin_reintento(inventario, monkeypatch):
    stock, servicio = inventario
    antes = _estado(stock)
    llamadas = []

    def preparar(ruta, entradas):
        llamadas.append((ruta, entradas))
        raise sqlite3.OperationalError("lectura fallida")

    def aplicar(ruta, entradas, *_):
        llamadas.append((ruta, entradas))
        raise TypeError("aplicación fallida")

    monkeypatch.setattr(nucleo, "nativo", SimpleNamespace(
        stock_recuento_preparar=preparar, stock_recuento_aplicar=aplicar))
    with pytest.raises(ErrorNegocio) as error:
        servicio.preparar({"B": 1})
    assert isinstance(error.value.__cause__, sqlite3.OperationalError)
    with pytest.raises(ErrorNegocio) as error:
        servicio.aplicar({"B": 1})
    assert isinstance(error.value.__cause__, TypeError)
    assert llamadas == [(str(stock.base), [("B", "1")]),
                        (str(stock.base), [("B", "1")])]
    assert _estado(stock) == antes
