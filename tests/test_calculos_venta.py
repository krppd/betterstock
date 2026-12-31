from datetime import date, datetime
from types import SimpleNamespace

import pytest

from models.calculos_venta import efectivo, validar_pagos
from models.producto import Producto
from models.venta import Venta
from models.venta_registrada import PagoVenta, RenglonVenta, VentaRegistrada
from services.ticket import _iva_por_alicuota
from utils import nucleo


def test_importes_con_fracciones_descuentos_recargo_y_varias_alicuotas(motor):
    venta = Venta()
    producto = Producto("A", "Oferta", precio_venta=200, precio_oferta=121)
    exento = Producto("B", "Exento", precio_venta=0.01, alicuota_iva=0)
    item = venta.agregar_cantidad(producto, .375)
    item.aplicar_descuento(12.75)
    venta.agregar_cantidad(exento, .5)
    venta.descuento_global = 13
    venta.recargo = 8.5
    oferta = 121 * .375 * (1 - 12.75 / 100)
    subtotal = oferta + .005
    descuento = subtotal * 13 / 100
    recargo = (subtotal - descuento) * 8.5 / 100
    total = round(subtotal - descuento + recargo, 2)
    assert venta.totales == (subtotal, descuento, recargo, total)
    assert item.subtotal == oferta
    assert item.neto == oferta - item.iva
    assert _iva_por_alicuota(venta) == {21: oferta - oferta / 1.21}
    recibo = VentaRegistrada.desde_venta(venta, date.today(), datetime.now())
    assert recibo.subtotal_detalle == subtotal
    assert recibo.monto_descuento_global == descuento
    assert recibo.monto_recargo == recargo
    assert recibo.iva_total == item.iva * (total / subtotal)
    assert recibo.total == total
    item.cantidad = 2
    item.aplicar_descuento(100)
    assert venta.total == 0 and recibo.total == total
    venta.vaciar()
    assert venta.totales == (0, 0, 0, 0)


@pytest.mark.parametrize("precio", [.005, 1.005, 2.675, 2.685, 99999999.99])
def test_ticket_conserva_round_y_el_historial_su_total_guardado(motor, precio):
    venta = Venta()
    venta.agregar_comodin("Ejemplo", 1, precio)
    assert venta.total == round(precio, 2)
    registrada = VentaRegistrada(date.today(), "12:00", 10, [
        RenglonVenta("A", "Ejemplo", 1, precio, 10.5)])
    assert registrada.total == 10
    assert registrada.iva_total == (precio - precio / 1.105) * (10 / precio)


def test_tolerancia_y_vuelto_de_varios_pagos(motor):
    pagos = (PagoVenta("efectivo", .01, recibido=1),
             PagoVenta("efectivo", 189.61, recibido=200),
             PagoVenta("transferencia", 10.38))
    assert efectivo(list(pagos[:2])) == (201, 11.38)
    assert validar_pagos(pagos, 199.99) == (200, True)
    assert validar_pagos(pagos, 200.01) == (200, True)
    assert validar_pagos(pagos, 200.02) == (200, False)


def test_el_carrito_no_oculta_un_error_del_nucleo(monkeypatch):
    def fallar(*_):
        raise RuntimeError("fallo de cálculo")

    venta = Venta()
    venta.agregar_comodin("Ejemplo", 1, 1)
    monkeypatch.setattr(nucleo, "nativo", SimpleNamespace(venta_totales=fallar))
    with pytest.raises(RuntimeError, match="fallo de cálculo"):
        _ = venta.total
