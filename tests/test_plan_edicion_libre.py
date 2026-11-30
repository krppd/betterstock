from __future__ import annotations

from datetime import date

import pytest
from PyQt6.QtWidgets import QApplication

from models.medio_pago import (
    MEDIO_DESCONOCIDO,
    MEDIOS,
    METODO_CREDITO,
    METODO_DEBITO,
    METODO_EFECTIVO,
    METODO_FIADO,
    METODO_MIXTO,
    METODO_MP,
    METODO_TRANSFERENCIA,
    nombre_de,
)
from models.producto import Producto
from models.venta_registrada import PagoVenta, RenglonVenta, VentaRegistrada
from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from repositories.venta_repositorio import VentaRepositorio
from services import plan_motor
from services.estadisticas_ventas import EstadisticasVentas
from services.gestor_stock import GestorStock
from services.gestor_ventas import GestorVentas
from services.medios_edicion import MEDIOS_DE_LA_EDICION, MEDIOS_PARA_ELEGIR
from services.planes import CONTACTO
from views.ventana_cobro import VentanaCobro
from views.ventana_dashboard import WorkerCargaDashboard


@pytest.fixture(scope="session")
def aplicacion() -> QApplication:
    existente = QApplication.instance()
    if existente is not None:
        return existente
    return QApplication([])


@pytest.fixture
def base_datos_dashboard(tmp_path):
    from repositories.cliente_repositorio import ClienteRepositorio
    from repositories.cuenta_repositorio import CuentaRepositorio
    from repositories.sqlite import conectar, ruta_db
    from services.gestor_fiado import GestorFiado

    base = ruta_db(tmp_path / "datos" / "betterstock.db")
    conectar(base).close()
    stock = GestorStock(
        ProductoRepositorio(base), MovimientoRepositorio(base), CategoriaRepositorio(base))
    stock.inicializar()
    estadisticas = EstadisticasVentas(VentaRepositorio(base))
    estadisticas.inicializar()
    fiado = GestorFiado(ClienteRepositorio(base), CuentaRepositorio(base))
    fiado.inicializar()
    return stock, estadisticas, fiado


def _cobro(tmp_path) -> VentanaCobro:
    stock = GestorStock(
        ProductoRepositorio(tmp_path / "productos.csv"),
        MovimientoRepositorio(tmp_path / "movimientos.csv"),
        CategoriaRepositorio(tmp_path / "categorias.csv"))
    stock.inicializar()
    stock.guardar_producto(Producto(
        codigo="1001", nombre="Martillo", precio_costo=600,
        precio_venta=1000, stock_actual=10, stock_minimo=2))
    estadisticas = EstadisticasVentas(VentaRepositorio(tmp_path / "ventas.csv"))
    estadisticas.inicializar()
    ventas = GestorVentas(stock, estadisticas)
    ventas.agregar_producto("1001")
    return VentanaCobro(ventas.venta)


def test_el_cobro_ofrece_efectivo_mp_transferencia_y_fiado():
    assert MEDIOS_DE_LA_EDICION == (
        METODO_EFECTIVO, METODO_MP, METODO_TRANSFERENCIA, METODO_FIADO)


def test_el_orden_del_combo_sigue_el_del_modelo():
    assert MEDIOS_PARA_ELEGIR == tuple(
        (etiqueta, codigo) for etiqueta, codigo in MEDIOS
        if codigo in MEDIOS_DE_LA_EDICION)


def test_debito_y_credito_no_estan_en_la_edicion():
    assert METODO_DEBITO not in MEDIOS_DE_LA_EDICION
    assert METODO_CREDITO not in MEDIOS_DE_LA_EDICION


def test_el_combo_del_cobro_no_tiene_medios_apagados(tmp_path, aplicacion):
    cobro = _cobro(tmp_path)
    combo = cobro.ui.cmbMetodo
    codigos = [combo.items[i].userData for i in range(len(combo.items))]
    assert codigos == list(MEDIOS_DE_LA_EDICION)
    assert all(item.isEnabled for item in combo.items)
    assert not any("(Pro)" in item.text for item in combo.items)


def test_el_pago_mixto_no_existe_en_la_edicion(tmp_path, aplicacion):
    cobro = _cobro(tmp_path)
    assert cobro.ui.cmbMetodo.findData(METODO_MIXTO) == -1
    assert cobro.pagos == ()


def test_el_cobro_no_tiene_los_controles_de_pagos_parciales(tmp_path, aplicacion):
    cobro = _cobro(tmp_path)
    for atributo in ("btnAgregar", "btnQuitar", "lblPagos",
                     "cmbMedioParcial", "lblMedioParcial"):
        assert not hasattr(cobro.ui, atributo), f"{atributo} no debería existir"


def test_la_edicion_libre_no_expone_limites():
    assert not hasattr(plan_motor, "limite")
    assert not hasattr(plan_motor, "plan_actual")
    assert not hasattr(plan_motor, "admite")
    assert plan_motor.__all__ == ("CONTACTO",)


def test_el_modulo_de_planes_solo_guarda_el_contacto():
    import services.planes as planes

    publico = {
        n for n in dir(planes)
        if not n.startswith("_") and n != "annotations"
    }
    assert publico == {"CONTACTO"}
    assert CONTACTO == "hola@betterstock.tech"


def test_una_venta_vieja_con_tarjeta_se_lee_completa(aplicacion):
    venta = VentaRegistrada(
        date(2026, 1, 10), "12:00:00", 3000.0,
        [RenglonVenta("1001", "Martillo", 3, 1000.0)],
        pagos=(PagoVenta(METODO_EFECTIVO, 1000),
               PagoVenta(METODO_DEBITO, 2000, datos="1234")))

    assert venta.medio_pago == "mixto"
    assert "Débito" in venta.medio_pago_texto
    assert sum(pago.importe for pago in venta.pagos) == 3000.0


def test_el_modelo_sigue_aceptando_cualquier_medio_del_enum():
    assert {METODO_DEBITO, METODO_CREDITO} <= {codigo for _, codigo in MEDIOS}
    assert nombre_de(METODO_CREDITO) != MEDIO_DESCONOCIDO
    assert len(MEDIOS) == 6


class _EstadisticasEspia(EstadisticasVentas):

    def __init__(self) -> None:
        self.rangos: list[tuple[date, date]] = []

    def resumen(self, desde, hasta):
        from services.estadisticas_ventas import ResumenPeriodo
        self.rangos.append((desde, hasta))
        return ResumenPeriodo(desde, hasta)

    def total_por_dia(self, desde, hasta):
        self.rangos.append((desde, hasta))
        return []

    def ventas_del_periodo(self, desde, hasta):
        return []

    def mas_vendidos(self, desde, hasta, limite=10):
        return []


@pytest.mark.parametrize("periodo", ["30d", "mes_actual", "mes_anterior", "12m"])
def test_el_worker_nunca_pide_mas_de_treinta_dias(periodo):
    espia = _EstadisticasEspia()
    worker = WorkerCargaDashboard(1, periodo, espia, None, None)
    worker.run()

    assert espia.rangos, "el worker tiene que consultar al menos un rango"
    for desde, hasta in espia.rangos:
        assert (hasta - desde).days + 1 <= 30, f"{periodo} pidió más de 30 días"


def test_el_dashboard_no_ofrece_el_periodo_anual(base_datos_dashboard, aplicacion):
    from views.ventana_dashboard import DashboardPrincipalWidget

    stock, estadisticas, fiado = base_datos_dashboard
    vista = DashboardPrincipalWidget(stock, estadisticas, fiado)

    assert "12m" not in vista.pill_rango._botones
    assert "30d" in vista.pill_rango._botones