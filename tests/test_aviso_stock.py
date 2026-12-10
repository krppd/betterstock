from __future__ import annotations

from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtTest import QTest

from config import ALERTAS_EN_AVISO_STOCK
from models.producto import Producto
from ui.widgets.toast import HostAvisos
from views.ventana_principal import TEXTO_ALERTA_STOCK, VentanaPrincipal



def _producto(codigo: str, nombre: str, actual: int, minimo: int) -> Producto:
    return Producto(codigo=codigo, nombre=nombre, precio_costo=10.0, precio_venta=20.0,
                    stock_actual=actual, stock_minimo=minimo)


def _criticos(cantidad: int) -> list[Producto]:
    return [_producto(str(1000 + n), f"Producto {n:02d}", 1 + n % 4, 5 + n % 3)
            for n in range(cantidad)]


def test_por_defecto_muestra_cinco() -> None:
    assert ALERTAS_EN_AVISO_STOCK == 5
    assert VentanaPrincipal.MAXIMO_ALERTAS_EN_MENSAJE == 5


def test_muestra_los_primeros_y_cuantos_quedan() -> None:
    filas = VentanaPrincipal.armar_filas_stock(_criticos(12), 5)
    assert len(filas) == 6
    assert filas[-1].nombre == "+7 más"
    assert all(fila.badge for fila in filas[:-1])


def test_sin_sobrante_no_agrega_la_fila_de_mas() -> None:
    filas = VentanaPrincipal.armar_filas_stock(_criticos(3), 5)
    assert len(filas) == 3
    assert all("más" not in fila.nombre for fila in filas)


def test_primero_los_que_no_tienen_stock() -> None:
    productos = [
        _producto("1", "Casi bien", 4, 5),
        _producto("2", "Mitad", 5, 10),
        _producto("3", "Agotado", 0, 3),
        _producto("4", "Muy poco", 1, 10),
    ]
    filas = VentanaPrincipal.armar_filas_stock(productos, 3)
    assert [fila.nombre for fila in filas] == ["Agotado", "Muy poco", "Mitad", "+1 más"]
    assert [fila.critico for fila in filas] == [True, False, False, False]


def test_el_aviso_no_ocupa_la_pantalla(aplicacion_global: QApplication) -> None:
    padre = QWidget()
    padre.resize(1000, 760)
    padre.show()
    host = HostAvisos(padre)
    host.mostrar(
        "",
        titulo="Alerta de stock",
        tipo="warning",
        duracion=0,
        filas=VentanaPrincipal.armar_filas_stock(_criticos(40), 5),
        intro=TEXTO_ALERTA_STOCK,
    )
    QTest.qWait(400)
    # La regla del producto es el 55% del alto del padre; un tope fijo
    # en px depende de las metricas de la fuente (Geist en Win10).
    assert host.avisos[0].height() <= round(padre.height() * 0.55)
    host.cerrar()
    padre.close()
