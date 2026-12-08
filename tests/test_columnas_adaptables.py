from PyQt6.QtWidgets import QHeaderView, QTableWidget

from views.ventana_base import VentanaBase


def test_solo_las_columnas_indicadas_se_ajustan_a_su_contenido():
    tabla = QTableWidget(1, 3)
    VentanaBase.estirar_columnas(tabla)
    encabezado = tabla.horizontalHeader()
    assert all(encabezado.sectionResizeMode(i) == QHeaderView.ResizeMode.Stretch for i in range(3))

    VentanaBase.estirar_columnas(tabla, columnas_compactas=(0, 2))
    assert encabezado.sectionResizeMode(0) == QHeaderView.ResizeMode.ResizeToContents
    assert encabezado.sectionResizeMode(1) == QHeaderView.ResizeMode.Stretch
    assert encabezado.sectionResizeMode(2) == QHeaderView.ResizeMode.ResizeToContents
