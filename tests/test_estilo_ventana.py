from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QApplication, QWidget

from ui import estilo_ventana
from ui.estilo_ventana import (
    aplicar_estilo_ventana,
    aplicar_titulo_oscuro,
    instalar_filtro_titulo_oscuro,
)


@pytest.mark.parametrize("build, nativo", [(17763, True), (19045, True), (22000, False), (26100, False)])
def test_marco_segun_version_de_windows(monkeypatch, build, nativo):
    version = SimpleNamespace(major=10, build=build)
    sistema = SimpleNamespace(platform="win32", getwindowsversion=lambda: version)
    monkeypatch.setattr(estilo_ventana, "sys", sistema)
    assert estilo_ventana.es_windows_10() is nativo


@pytest.fixture(scope="session")
def aplicacion() -> QApplication:
    existente = QApplication.instance()
    if existente is not None:
        return existente
    return QApplication([])


def test_no_tumba_la_app_sin_windows(aplicacion: QApplication) -> None:
    ventana = QWidget()
    ventana.resize(400, 300)
    ventana.show()
    resultado = aplicar_estilo_ventana(ventana)
    assert isinstance(resultado, bool)
    if sys.platform != "win32":
        assert resultado is False


def test_no_tumba_la_app_con_una_ventana_sin_pantalla(aplicacion: QApplication) -> None:
    ventana = QWidget()
    assert aplicar_estilo_ventana(ventana) in (True, False)


def test_titulo_oscuro_no_tumba_la_app_sin_windows(aplicacion: QApplication) -> None:
    ventana = QWidget()
    ventana.show()
    resultado = aplicar_titulo_oscuro(ventana, True)
    assert isinstance(resultado, bool)
    if sys.platform != "win32":
        assert resultado is False


def test_filtro_de_titulo_se_instala_una_sola_vez(aplicacion: QApplication) -> None:
    instalar_filtro_titulo_oscuro()
    primero = aplicacion._bt_filtro_titulo
    instalar_filtro_titulo_oscuro()
    assert aplicacion._bt_filtro_titulo is primero


def test_el_filtro_tolera_window_activate(aplicacion: QApplication) -> None:
    from PyQt6.QtCore import QEvent

    instalar_filtro_titulo_oscuro()
    ventana = QWidget()
    ventana.resize(300, 200)
    ventana.show()
    aplicacion.processEvents()
    # No debe tumbar la app: el repintado diferido corre en el loop.
    aplicacion.sendEvent(ventana, QEvent(QEvent.Type.WindowActivate))
    aplicacion.processEvents()
    ventana.close()


def test_asegurar_menu_sistema_en_ventana(aplicacion: QApplication) -> None:
    from ui.estilo_ventana import asegurar_menu_sistema

    ventana = QWidget()
    ventana.resize(300, 200)
    ventana.show()
    aplicacion.processEvents()
    resultado = asegurar_menu_sistema(ventana)
    if sys.platform == "win32":
        assert resultado is True
        from PyQt6.QtGui import QGuiApplication

        if QGuiApplication.platformName() != "offscreen":
            # Con QPA real el bit WS_SYSMENU queda en el estilo; en
            # offscreen no hay HWND de verdad y la lectura da 0.
            import ctypes
            from ctypes import wintypes

            obtener = ctypes.windll.user32.GetWindowLongPtrW
            obtener.restype = ctypes.c_ssize_t
            obtener.argtypes = (wintypes.HWND, ctypes.c_int)
            estilo = obtener(wintypes.HWND(int(ventana.winId())), -16)
            assert estilo & 0x00080000
    else:
        assert resultado is False
    ventana.close()


def test_acento_sistema_es_color_o_none() -> None:
    import re

    from ui.estilo_ventana import acento_sistema_win10

    resultado = acento_sistema_win10()
    assert resultado is None or re.fullmatch(r"#[0-9A-Fa-f]{6}", resultado)
