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
