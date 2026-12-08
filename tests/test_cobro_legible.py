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
