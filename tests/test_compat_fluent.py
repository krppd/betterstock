from __future__ import annotations

import time

from PyQt6 import sip
from PyQt6.QtCore import QDate, QtMsgType, qInstallMessageHandler
from PyQt6.QtWidgets import QApplication


def test_el_calendario_no_deja_warnings_al_desconectar() -> None:
    from qfluentwidgets import CalendarPicker

    warnings: list[str] = []
    qInstallMessageHandler(
        lambda tipo, contexto, mensaje: warnings.append(mensaje)
        if tipo == QtMsgType.QtWarningMsg else None
    )
    selector = CalendarPicker()
    try:
        selector.setDate(QDate.currentDate())
        selector._showCalendarView()
        limite = time.time() + 1.0
        while time.time() < limite:
            QApplication.processEvents()
            time.sleep(0.01)
    finally:
        sip.delete(selector)
        QApplication.processEvents()
        qInstallMessageHandler(None)

    assert not [w for w in warnings if "wildcard" in w], warnings


def test_hoja_global_instala_vigilantes_reales(aplicacion_global, monkeypatch):
    from PyQt6.QtWidgets import QWidget

    from ui import gestor_tema

    ss = gestor_tema._ss
    monkeypatch.setattr(ss, "_betterstock_parcheado", False, raising=False)
    monkeypatch.setattr(ss, "setStyleSheet", ss.setStyleSheet)
    monkeypatch.setattr(ss, "addStyleSheet", ss.addStyleSheet)
    gestor_tema.GestorTema(aplicacion_global)._parchear()
    widget = QWidget()
    ss.setStyleSheet(widget, gestor_tema.FluentStyleSheet.LABEL)
    assert ss._betterstock_parcheado
    assert not widget.styleSheet()
    assert len(widget._bt_vigilantes) == 2
    assert widget in gestor_tema._vigilados
    gestor_tema._vigilados.discard(widget)
    for vigilante in widget._bt_vigilantes:
        widget.removeEventFilter(vigilante)
    del widget._bt_vigilantes


def test_parche_de_hojas_no_se_instala_sin_vigilantes(aplicacion_global, monkeypatch):
    from ui import gestor_tema

    ss = gestor_tema._ss
    original = ss.setStyleSheet
    monkeypatch.setattr(ss, "_betterstock_parcheado", False, raising=False)
    monkeypatch.delattr(ss, "DirtyStyleSheetWatcher")
    gestor_tema.GestorTema(aplicacion_global)._parchear()
    assert ss.setStyleSheet is original
    assert not ss._betterstock_parcheado


def test_configuracion_fluent_recurre_a_api_publica(aplicacion_global, monkeypatch):
    from types import SimpleNamespace

    import qfluentwidgets

    from ui import estilos, gestor_tema

    temas = []
    colores = []
    monkeypatch.setattr(estilos, "acento_sistema_win10", lambda: None)
    monkeypatch.setattr(qfluentwidgets, "qconfig", SimpleNamespace())
    monkeypatch.setattr(gestor_tema, "setTheme", lambda tema, **kw: temas.append(tema))
    monkeypatch.setattr(qfluentwidgets, "setThemeColor", lambda color, **kw: colores.append(color))
    gestor_tema.GestorTema(aplicacion_global)._fijar_qconfig(True)
    assert temas == [qfluentwidgets.Theme.DARK]
    assert colores == [estilos.color_fluent(True)]


def test_calendario_sin_callback_privado_conserva_upstream(monkeypatch):
    from qfluentwidgets.components.date_time.calendar_view import ScrollViewBase

    from ui.compat_fluent import _arreglar_scroll_del_calendario

    monkeypatch.delattr(ScrollViewBase, "_onFirstScrollFinished")
    _arreglar_scroll_del_calendario()
    assert not hasattr(ScrollViewBase, "_onFirstScrollFinished")
