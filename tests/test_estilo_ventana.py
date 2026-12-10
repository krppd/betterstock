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
