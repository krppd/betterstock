from __future__ import annotations

from datetime import date
import pytest
from PyQt6.QtCore import QThreadPool
from PyQt6.QtWidgets import QApplication

from models.venta_registrada import RenglonVenta, VentaRegistrada
from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from repositories.sqlite import conectar, ruta_db
from repositories.venta_repositorio import VentaRepositorio
from services.estadisticas_ventas import EstadisticasVentas
from services.gestor_stock import GestorStock
from views.ventana_dashboard import DashboardPrincipalWidget, WorkerCargaDashboard


@pytest.fixture(scope="session")
def aplicacion() -> QApplication:
    existente = QApplication.instance()
    if existente is not None:
        return existente
    return QApplication([])


@pytest.fixture
def base_datos(tmp_path):
    base = ruta_db(tmp_path / "datos" / "betterstock.db")
    conectar(base).close()

    repo_stock = ProductoRepositorio(base)
    repo_movs = MovimientoRepositorio(base)
    repo_cats = CategoriaRepositorio(base)
    repo_ventas = VentaRepositorio(base)

    stock = GestorStock(repo_stock, repo_movs, repo_cats)
    stock.inicializar()
    estadisticas = EstadisticasVentas(repo_ventas)
    estadisticas.inicializar()
    return stock, estadisticas, repo_ventas


def test_worker_carga_dashboard_ejecuta_consultas(aplicacion, base_datos):
    stock, estadisticas, repo_ventas = base_datos
    renglones = [RenglonVenta("P1", "Yerba Mate", 2.0, 750.0)]
    repo_ventas.agregar(
        VentaRegistrada(
            fecha=date.today(),
            hora="10:00",
            total=1500.0,
            detalle=renglones,
            estado=VentaRegistrada.ESTADO_ACTIVA,
            medio_pago="Efectivo",
        )
    )

    worker = WorkerCargaDashboard(1, "hoy", estadisticas, stock)
    resultado = []
    worker.signals.datos_listos.connect(resultado.append)
    worker.run()

    assert len(resultado) == 1
    datos = resultado[0]
    assert datos["id_carga"] == 1
    assert datos["total_ventas"] == 1500.0
    assert datos["cant_pedidos"] == 1
    assert len(datos["filas_ventas"]) == 1
    assert len(datos["filas_top"]) == 1
    assert "filas_clientes" not in datos


def test_panel_muestra_las_ultimas_cuatro_ventas_por_fecha_hora_e_id(base_datos):
    _, estadisticas, repo = base_datos
    for hora in ("10:01", "10:03", "10:00", "10:02", "10:03"):
        repo.agregar(VentaRegistrada(date.today(), hora, 10, [], medio_pago="efectivo"))
    worker = WorkerCargaDashboard(1, "hoy", estadisticas, None)
    resultado = []
    worker.signals.datos_listos.connect(resultado.append)
    worker.run()
    assert [v["titulo"] for v in resultado[0]["filas_ventas"]] == [
        "Venta #5", "Venta #2", "Venta #4", "Venta #1"]


def test_dashboard_recargar_datos_asincrono(aplicacion, base_datos):
    stock, estadisticas, repo_ventas = base_datos
    renglones = [RenglonVenta("P2", "Café Molido", 1.0, 2000.0)]
    repo_ventas.agregar(
        VentaRegistrada(
            fecha=date.today(),
            hora="11:30",
            total=2000.0,
            detalle=renglones,
            estado=VentaRegistrada.ESTADO_ACTIVA,
            medio_pago="Efectivo",
        )
    )

    vista = DashboardPrincipalWidget(stock, estadisticas)
    QThreadPool.globalInstance().waitForDone(3000)
    aplicacion.processEvents()

    assert "2.000" in vista.kpi_ventas.lbl_valor.text() and ",00" in vista.kpi_ventas.lbl_valor.text()
    assert "1" in vista.kpi_pedidos.lbl_valor.text()
    assert len(vista.tablaVentas._filas) == 1
    assert len(vista.tablaTop._filas) == 1


def test_dashboard_senales_ver_mas(aplicacion, base_datos):
    stock, estadisticas, _ = base_datos
    vista = DashboardPrincipalWidget(stock, estadisticas)

    recibidas = []
    vista.solicitar_ver_ventas.connect(lambda: recibidas.append("ventas"))
    vista.solicitar_ver_ranking.connect(lambda: recibidas.append("ranking"))

    vista.solicitar_ver_ventas.emit()
    vista.solicitar_ver_ranking.emit()

    assert recibidas == ["ventas", "ranking"]

