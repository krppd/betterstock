from PyQt6.QtWidgets import QWidget

from scripts.verificar_texto import TAMANO_VENTANA, _ajustar_tamano, _argumentos


def test_perfiles_opcionales_no_cambian_el_escenario_normal():
    base = _argumentos([])
    assert not any(vars(base).values())
    extremos = _argumentos(["--minimo", "--tactil", "--dpi-125", "--datos-extremos"])
    assert all(vars(extremos).values())


def test_escenario_minimo_respeta_el_minimo_del_widget():
    ventana = QWidget()
    ventana.setMinimumSize(333, 222)
    _ajustar_tamano(ventana, False)
    assert (ventana.width(), ventana.height()) == TAMANO_VENTANA
    _ajustar_tamano(ventana, True)
    assert (ventana.width(), ventana.height()) == (333, 222)
