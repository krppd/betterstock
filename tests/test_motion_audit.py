from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QTableWidgetItem
from qfluentwidgets import Theme, setTheme

from ui.fluent import color
from views.ventana_ventas import VentanaVentas


def test_los_colores_de_ventas_cambian_sin_perder_seleccion(aplicacion_global):
    vista = VentanaVentas(None, None)
    try:
        tabla = vista.tblVentas
        tabla.setRowCount(1)
        item = QTableWidgetItem("Especial")
        item.setForeground(QColor(color("alerta")))
        tabla.setItem(0, 0, item)
        tabla.selectRow(0)
        for tema in (Theme.DARK, Theme.LIGHT):
            setTheme(tema)
            aplicacion_global.processEvents()
            assert color("exito") in vista.lblTotal.styleSheet()
            assert item.foreground().color() == QColor(color("alerta"))
            assert item.isSelected()
    finally:
        vista.deleteLater()
        setTheme(Theme.LIGHT)


def test_login_reducido_muestra_logo_final_sin_temporizador(monkeypatch):
    from services import preferencias
    from views.ventana_login import VentanaLogin

    monkeypatch.setattr(preferencias, "reducir_animaciones", lambda: True)
    vista = VentanaLogin(None)
    try:
        assert vista._indice_cuadro == vista.CUADROS_TIRA - 1
        assert not vista.ui.lblLogo.pixmap().isNull()
        assert not vista._temporizador_logo.isActive()
        assert vista._tira_logo is None
    finally:
        vista.deleteLater()
