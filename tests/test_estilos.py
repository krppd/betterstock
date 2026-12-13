from __future__ import annotations


def test_las_fuentes_se_registran_una_sola_vez() -> None:
    from ui import estilos

    estilos._cargar_fuentes()
    identificadores = list(estilos._fuentes_cache[2])
    assert identificadores, "las fuentes empaquetadas deberían quedar registradas"

    estilos._cargar_fuentes()
    assert estilos._fuentes_cache[2] == identificadores


def test_el_estilo_es_el_nativo_en_windows(monkeypatch) -> None:
    from ui import estilos

    monkeypatch.setattr(estilos.sys, "platform", "win32")
    assert estilos._estilo_base() == "windowsvista"

    monkeypatch.setattr(estilos.sys, "platform", "linux")
    assert estilos._estilo_base() == "Fusion"


def _gestor_limpio():
    from PyQt6.QtWidgets import QApplication

    from ui import estilos
    from ui import gestor_tema
    from ui.gestor_tema import GestorTema

    aplicacion = QApplication.instance() or QApplication([])
    estilos.aplicar_escala(estilos.ESCALA_NORMAL)
    gestor_tema._botones.clear()
    gestor_tema._vigilados.clear()
    gestor = GestorTema(aplicacion)
    gestor.instalar()
    return gestor


def _contar_hojas(monkeypatch) -> dict[str, int]:
    from PyQt6.QtWidgets import QApplication, QWidget

    contador = {"global": 0, "widget": 0}
    original_global = QApplication.setStyleSheet
    original_widget = QWidget.setStyleSheet

    def global_(self, hoja):
        contador["global"] += 1
        return original_global(self, hoja)

    def widget_(self, hoja):
        contador["widget"] += 1
        return original_widget(self, hoja)

    monkeypatch.setattr(QApplication, "setStyleSheet", global_)
    monkeypatch.setattr(QWidget, "setStyleSheet", widget_)
    return contador


def test_cambio_de_tema_aplica_una_sola_hoja(monkeypatch) -> None:
    from qfluentwidgets import isDarkTheme

    gestor = _gestor_limpio()
    contador = _contar_hojas(monkeypatch)

    gestor.aplicar(not isDarkTheme())

    assert contador["global"] == 1


def test_qfluent_no_hace_update_style_sheet_en_el_cambio(monkeypatch) -> None:
    from qfluentwidgets import isDarkTheme
    from qfluentwidgets.common import style_sheet

    gestor = _gestor_limpio()

    def fallar(*_args, **_kwargs):
        raise AssertionError("updateStyleSheet no debe correr al cambiar de tema")

    monkeypatch.setattr(style_sheet, "updateStyleSheet", fallar)
    gestor.aplicar(not isDarkTheme())


def test_idempotencia(monkeypatch) -> None:
    from qfluentwidgets import isDarkTheme

    gestor = _gestor_limpio()
    contador = _contar_hojas(monkeypatch)

    gestor.aplicar(isDarkTheme())
    gestor.aplicar(isDarkTheme())

    assert contador["global"] == 0


def test_obtener_gestor_tarde_no_reaplica_la_hoja_global(monkeypatch) -> None:
    from PyQt6.QtWidgets import QApplication, QWidget

    from ui import gestor_tema

    aplicacion = QApplication.instance()
    widget = QWidget()
    try:
        contador = _contar_hojas(monkeypatch)
        monkeypatch.setattr(gestor_tema, "_GESTOR", None)

        gestor = gestor_tema.obtener_gestor(aplicacion)

        assert gestor is not None
        assert contador["global"] == 0
    finally:
        widget.deleteLater()


def test_cambio_de_tema_reutiliza_estilo_y_hoja_de_botones(monkeypatch):
    from unittest.mock import Mock

    from PyQt6 import sip
    from qfluentwidgets import PrimaryPushButton, PushButton, Theme, qconfig

    from ui import estilos, gestor_tema

    gestor = _gestor_limpio()
    botones = [PushButton(), PrimaryPushButton()]
    eliminado = PushButton()
    sip.delete(eliminado)
    estilo = Mock(wraps=estilos._asegurar_estilo)
    original_acento = qconfig.get(qconfig.themeColor).name()
    acento = Mock()
    original = gestor_tema.getStyleSheet
    hojas = Mock(wraps=original)
    monkeypatch.setattr(estilos, "_asegurar_estilo", estilo)
    monkeypatch.setattr(estilos, "acento_sistema_win10", acento)
    monkeypatch.setattr(gestor_tema, "getStyleSheet", hojas)

    for oscuro, tema in [(True, Theme.DARK), (False, Theme.LIGHT)]:
        acento.return_value = "#3366ad" if oscuro else original_acento
        gestor.aplicar(oscuro)
        acento.assert_called_once_with()
        acento.reset_mock()
        estilo.assert_not_called()
        assert qconfig.theme == tema
        assert qconfig.get(qconfig.themeColor).name() == acento.return_value
        assert qconfig.get(qconfig.fontFamilies)[0] == estilos.FAMILIA_FUENTE
        assert eliminado not in gestor_tema._botones
        assert eliminado not in gestor_tema._vigilados
        boton = gestor_tema.FluentStyleSheet.BUTTON
        assert sum(llamada.args[0] is boton for llamada in hojas.call_args_list) == 1
        hojas.reset_mock()
        esperada = original(boton, tema)
        assert all(widget.styleSheet() == esperada for widget in botones)
