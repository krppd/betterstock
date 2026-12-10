from __future__ import annotations

from datetime import date

import pytest
from PyQt6.QtCore import QDate, QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication

from models.producto import Producto
from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from repositories.sqlite import conectar, ruta_db
from services.gestor_stock import GestorStock
from views.ventana_reportes import VentanaReportes


@pytest.fixture(scope="session")
def aplicacion() -> QApplication:
    existente = QApplication.instance()
    if existente is not None:
        return existente
    return QApplication([])


@pytest.fixture
def reportes(tmp_path, aplicacion) -> VentanaReportes:
    base = ruta_db(tmp_path / "datos" / "betterstock.db")
    conectar(base).close()
    stock = GestorStock(
        ProductoRepositorio(base), MovimientoRepositorio(base), CategoriaRepositorio(base))
    stock.inicializar()
    stock.guardar_producto(Producto(
        codigo="1", nombre="Yerba", precio_costo=100, precio_venta=200,
        stock_actual=10, stock_minimo=2))
    stock.registrar_movimiento("Entrada", "1", 5, date.today(), motivo="compra")
    ventana = VentanaReportes(stock)
    ventana.resize(700, 400)
    ventana.show()
    aplicacion.processEvents()
    return ventana


def _click(campo, aplicacion) -> None:
    evento = QMouseEvent(
        QEvent.Type.MouseButtonPress, QPointF(10, 10),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier)
    aplicacion.sendEvent(campo.lineEdit(), evento)
    aplicacion.processEvents()


def test_el_calendario_esta_cerrado_hasta_que_se_usa(reportes):
    # Sin popup interno: no hay calendario escondido listo para abrirse;
    # el unico camino es el CalendarView de Fluent al hacer clic.
    assert not reportes.ui.dateDesde.calendarPopup()
    calendario = reportes.ui.dateDesde.calendarWidget()
    assert calendario is None or not calendario.isVisible()


def test_un_clic_en_el_campo_abre_el_calendario(reportes, aplicacion):
    from PyQt6.QtCore import QTimer
    from qfluentwidgets.components.date_time.calendar_view import CalendarView

    abiertas = []

    def cerrar():
        for top in aplicacion.topLevelWidgets():
            if isinstance(top, CalendarView) and top.isVisible():
                abiertas.append(top)
                top.close()

    QTimer.singleShot(150, cerrar)
    _click(reportes.ui.dateDesde, aplicacion)
    assert abiertas


def test_un_clic_fuera_del_texto_abre_el_calendario(reportes, aplicacion):
    # El click en la flecha/borde del campo no pasa por el lineEdit:
    # antes abria el popup interno, que elide los dias a «...».
    from PyQt6.QtCore import QTimer
    from qfluentwidgets.components.date_time.calendar_view import CalendarView

    campo = reportes.ui.dateDesde
    assert not campo.calendarPopup()
    abiertas = []

    def cerrar():
        for top in aplicacion.topLevelWidgets():
            if isinstance(top, CalendarView) and top.isVisible():
                abiertas.append(top)
                top.close()

    QTimer.singleShot(150, cerrar)
    evento = QMouseEvent(
        QEvent.Type.MouseButtonPress, QPointF(10, 10),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier)
    aplicacion.sendEvent(campo, evento)
    aplicacion.processEvents()
    assert abiertas


def test_el_campo_de_fecha_explica_como_se_usa(reportes):
    for campo in (reportes.ui.dateDesde, reportes.ui.dateHasta):
        assert campo.toolTip(), "el campo tiene que decir cómo se elige la fecha"


def test_un_rango_invertido_avisa_en_vez_de_quedar_vacio(reportes):
    avisos: list[tuple[str, str]] = []
    reportes.mostrar_advertencia = lambda titulo, mensaje: avisos.append((titulo, mensaje))
    reportes.ui.dateDesde.setDate(QDate.currentDate())
    reportes.ui.dateHasta.setDate(QDate(2020, 1, 1))

    reportes.filtrar_reportes()

    assert len(avisos) == 1
    assert "desde" in avisos[0][1]


def test_un_rango_valido_sigue_filtrando(reportes):
    avisos: list[tuple[str, str]] = []
    reportes.mostrar_advertencia = lambda titulo, mensaje: avisos.append((titulo, mensaje))
    reportes.ui.dateDesde.setDate(QDate.currentDate().addDays(-30))
    reportes.ui.dateHasta.setDate(QDate.currentDate())

    reportes.filtrar_reportes()

    assert not avisos
    assert reportes.ui.tableWidget.rowCount() == 1


def test_calendario_se_abre_legible_y_aplica_la_fecha(reportes, aplicacion):
    from PyQt6.QtCore import QTimer
    from qfluentwidgets.components.date_time.calendar_view import CalendarView

    campo = reportes.ui.dateDesde

    def elegir() -> None:
        for top in aplicacion.topLevelWidgets():
            if isinstance(top, CalendarView) and top.isVisible():
                assert top.width() >= 300
                top.dateChanged.emit(QDate(2026, 1, 15))
                return

    QTimer.singleShot(150, elegir)
    _click(campo, aplicacion)
    assert campo.date() == QDate(2026, 1, 15)
