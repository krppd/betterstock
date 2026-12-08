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
