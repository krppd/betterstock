import gc
from weakref import ref

import pytest
from PyQt6 import sip
from PyQt6.QtWidgets import QWidget
from qfluentwidgets import Theme, qconfig

from ui.fluent import conectar_tema


def test_conectar_tema_desconecta_cada_widget_destruido():
    class Widget(QWidget):
        def actualizar(self):
            llamadas.append("tema")

    llamadas = []
    senal = qconfig.themeChanged
    conexiones = qconfig.receivers(senal)
    for _ in range(3):
        widget = Widget()
        conectar_tema(widget.actualizar)
        assert qconfig.receivers(senal) == conexiones + 1
        senal.emit(Theme.DARK)
        sip.delete(widget)
        assert qconfig.receivers(senal) == conexiones
        senal.emit(Theme.LIGHT)
    assert llamadas == ["tema"] * 6


def test_conectar_tema_no_retiene_dueno_python():
    class Vista:
        def actualizar(self):
            pass

    conexiones = qconfig.receivers(qconfig.themeChanged)
    vista = Vista()
    referencia = ref(vista)
    conectar_tema(vista.actualizar)
    assert qconfig.receivers(qconfig.themeChanged) == conexiones + 1
    del vista
    gc.collect()
    assert referencia() is None
    assert qconfig.receivers(qconfig.themeChanged) == conexiones


def test_conectar_tema_propaga_error_inicial_sin_registrar_callback():
    def actualizar():
        raise ValueError("tema inválido")

    conexiones = qconfig.receivers(qconfig.themeChanged)
    with pytest.raises(ValueError, match="tema inválido"):
        conectar_tema(actualizar)
    assert qconfig.receivers(qconfig.themeChanged) == conexiones


@pytest.mark.parametrize("oscuro", [False, True])
def test_paleta_fluent_hereda_tokens_y_conserva_contraste(monkeypatch, oscuro):
    from ui import fluent
    from ui.tema import COLORES, COLORES_OSCUROS

    monkeypatch.setattr(fluent, "es_oscuro", lambda: oscuro)
    tokens = COLORES_OSCUROS if oscuro else COLORES
    assert fluent.color("primario") == fluent.color("acento") == tokens["acento_fluent"]
    assert fluent.color("error") == tokens["rojo_texto"]
    assert fluent.color("pastilla_positiva") == tokens["pastilla_positiva"]
    assert fluent.color("transparent") == "transparent"

    def luminancia(color):
        rgb = [int(color[inicio:inicio + 2], 16) / 255 for inicio in (1, 3, 5)]
        r, g, b = (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in rgb)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    fondo = luminancia(fluent.color("fondo_tarjeta"))
    for clave in ("texto", "texto_suave", "texto_secundario", "exito", "error"):
        bajo, alto = sorted((fondo, luminancia(fluent.color(clave))))
        assert (alto + 0.05) / (bajo + 0.05) >= 4.5, clave
