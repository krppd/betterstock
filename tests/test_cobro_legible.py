from PyQt6.QtGui import QFontMetrics

from models.producto import Producto
from models.venta import Venta
from ui.estilos import aplicar_escala, escala
from views.ventana_cobro import VentanaCobro


def test_total_extremo_visible_en_cobro_con_escala_tactil(aplicacion_global):
    anterior = escala()
    aplicar_escala(1.5)
    venta = Venta()
    venta.agregar_unidad(Producto(codigo="X", nombre="Repuesto", precio_venta=Producto.PRECIO_MAXIMO))
    venta.agregar_unidad(Producto(codigo="Y", nombre="Caja", precio_venta=5250))
    dialogo = VentanaCobro(venta)
    try:
        dialogo.show()
        aplicacion_global.processEvents()
        total = dialogo.lblTotalCobrar
        assert total.width() >= QFontMetrics(total.font()).boundingRect(total.text()).width()
        assert dialogo.width() > 380
    finally:
        dialogo.close()
        dialogo.deleteLater()
        aplicar_escala(anterior)


def test_dialogo_porcentaje_acepta_y_cancela(aplicacion_global):
    from PyQt6.QtWidgets import QDialog

    from views.dialogo_cantidad import DialogoPorcentaje

    dialogo = DialogoPorcentaje("Recargo", "Recargo sobre el total %:", 4.5)
    dialogo.show()
    aplicacion_global.processEvents()
    assert dialogo.campo.value() == 4.5
    dialogo.campo.setValue(10)
    dialogo.btnAceptar.click()
    assert dialogo.result() == QDialog.DialogCode.Accepted
    assert dialogo.porcentaje() == 10.0
    dialogo.deleteLater()

    cancelado = DialogoPorcentaje("Recargo", "Recargo sobre el total %:", 4.5)
    cancelado.show()
    cancelado.btnCancelar.click()
    assert cancelado.result() == QDialog.DialogCode.Rejected
    cancelado.deleteLater()
