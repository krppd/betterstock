from __future__ import annotations

import pytest
from PyQt6.QtGui import QShortcut
from PyQt6.QtWidgets import QApplication

from repositories.caja_movimiento_repositorio import CajaMovimientoRepositorio
from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.cierre_repositorio import CierreRepositorio
from repositories.cliente_repositorio import ClienteRepositorio
from repositories.codigo_repositorio import CodigoRepositorio
from repositories.comercio_repositorio import ComercioRepositorio
from repositories.cuenta_repositorio import CuentaRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from repositories.turno_repositorio import TurnoRepositorio
from repositories.usuario_repositorio import UsuarioRepositorio
from repositories.venta_repositorio import VentaRepositorio
from services.autenticacion import Autenticacion
from services.caja import ServicioCaja
from services.cierre_caja import ServicioCierre
from services.estadisticas_ventas import EstadisticasVentas
from services.gestor_anulaciones import GestorAnulaciones
from services.gestor_comercio import GestorComercio
from services.gestor_fiado import GestorFiado
from services.gestor_stock import GestorStock
from services.gestor_ventas import GestorVentas
from services.turnos import ServicioTurnos
from views.ventana_principal import VentanaPrincipal


@pytest.fixture(scope="session")
def aplicacion() -> QApplication:
    existente = QApplication.instance()
    if existente is not None:
        return existente
    return QApplication([])


@pytest.fixture
def principal(aplicacion, tmp_path) -> VentanaPrincipal:
    db = tmp_path / "betterstock.db"
    gestor_stock = GestorStock(
        ProductoRepositorio(db), MovimientoRepositorio(db), CategoriaRepositorio(db))
    autenticacion = Autenticacion(UsuarioRepositorio(db))
    gestor_comercio = GestorComercio(ComercioRepositorio(db))
    estadisticas = EstadisticasVentas(VentaRepositorio(db))
    fiado = GestorFiado(ClienteRepositorio(db), CuentaRepositorio(db))
    cierre = ServicioCierre(estadisticas, CierreRepositorio(db), fiado)
    turnos = ServicioTurnos(
        TurnoRepositorio(db), VentaRepositorio(db), CuentaRepositorio(db))
    caja = ServicioCaja(CajaMovimientoRepositorio(db), cierres=cierre, turnos=turnos,
                        codigos=CodigoRepositorio(db))
    cierre.caja = caja
    turnos.caja = caja
    gestor_ventas = GestorVentas(gestor_stock, estadisticas, fiado, cierre)
    anulaciones = GestorAnulaciones(gestor_ventas, CodigoRepositorio(db))
    for servicio in (gestor_stock, autenticacion, gestor_comercio, estadisticas,
                     fiado, cierre, turnos, caja, anulaciones):
        servicio.inicializar()
    ventana = VentanaPrincipal(
        gestor_stock, gestor_comercio, estadisticas, cierre, "dueno", fiado,
        gestor_ventas=gestor_ventas, anulaciones=anulaciones,
        permiso="administrador", autenticacion=autenticacion, turnos=turnos, caja=caja)
    yield ventana
    ventana.permitir_cierre()
    ventana.close()
    ventana.deleteLater()


def test_el_panel_lateral_no_tapa_el_contenido(principal) -> None:
    principal.resize(1400, 900)
    principal.show()
    QApplication.processEvents()
    panel = principal.navigationInterface.panel
    assert principal.stackedWidget.geometry().left() >= panel.width()


def test_el_contenido_empieza_al_derecho_del_panel(principal) -> None:
    principal.resize(1400, 900)
    principal.show()
    QApplication.processEvents()
    panel = principal.navigationInterface.panel
    assert principal.stackedWidget.x() >= panel.x() + panel.width() - 1


def test_el_panel_no_queda_flotuando_sobre_el_contenido(principal) -> None:
    principal.resize(1400, 900)
    principal.show()
    QApplication.processEvents()
    assert principal.navigationInterface.width() >= \
        principal.navigationInterface.panel.width()


def test_avatar_comercio_configurado(principal) -> None:
    assert hasattr(principal, "_card_tienda")
    avatar = principal._card_tienda.avatar
    assert not avatar.image.isNull()
    pix = principal._crear_avatar_comercio("#1E8149")
    assert not pix.isNull()
    assert pix.width() == 64


def test_el_cambio_de_pagina_no_usa_animacion_pop(principal) -> None:
    assert principal._paginas.isAnimationEnabled() is False


def test_alternar_tema_aplica_modo(principal) -> None:
    from qfluentwidgets import isDarkTheme
    principal.show()
    QApplication.processEvents()
    inicial = isDarkTheme()
    principal._alternar_tema()
    QApplication.processEvents()
    assert isDarkTheme() != inicial
    # Restaurar
    principal._alternar_tema()
    QApplication.processEvents()


def test_marcar_activa_ignora_rutas_invalidas_y_marca_las_validas(
        principal, monkeypatch) -> None:
    seleccionados: list[str] = []
    monkeypatch.setattr(
        principal.navigationInterface, "setCurrentItem", seleccionados.append)

    principal._marcar_activa("ruta_inexistente")
    assert seleccionados == []

    principal._marcar_activa("inicio")
    assert seleccionados == ["inicio"]


def test_el_timer_de_refuerzo_se_arma_al_mostrar_y_se_detiene_al_cerrar(
        principal) -> None:
    principal.show()
    QApplication.processEvents()
    assert principal._timer_refuerzo.isActive()

    principal.permitir_cierre()
    principal.close()
    assert not principal._timer_refuerzo.isActive()


def test_atajos_de_funciones_terminan_en_f7(principal) -> None:
    teclas = {atajo.key().toString() for atajo in principal.findChildren(QShortcut)}
    assert {f"F{numero}" for numero in range(1, 8)} <= teclas
    assert "F8" not in teclas  # Estadísticas es premium: vive solo en el release
    assert principal.navigationInterface.widget("clientes") is not None


def test_ver_mas_del_dashboard_muestra_mas_funciones(principal, monkeypatch) -> None:
    avisos: list[tuple[str, str]] = []
    monkeypatch.setattr(
        principal, "mostrar_informacion",
        lambda titulo, mensaje: avisos.append((titulo, mensaje)))

    principal._dashboard.solicitar_ver_ventas.emit()
    principal._dashboard.solicitar_ver_ranking.emit()

    assert len(avisos) == 2
    assert all(titulo == "Más funciones" for titulo, _ in avisos)
    assert "sitio web oficial" in avisos[0][1]



def test_la_alerta_de_stock_usa_el_aviso_rico(principal) -> None:
    from models.producto import Producto
    from ui.widgets.toast import ContenidoAviso

    principal._gestor_stock.guardar_producto(Producto(
        codigo="9001", nombre="Yerba", precio_costo=10.0, precio_venta=20.0,
        stock_actual=0, stock_minimo=5))
    principal.verificar_alertas()

    host = principal._host_avisos()
    assert len(host.avisos) == 1
    aviso = host.avisos[0]
    assert aviso._titulo.text() == "Alerta de stock"
    assert isinstance(aviso._contenido, ContenidoAviso)
    assert host.cola.items[0].duracion == 0
    assert host.cola.items[0].key == "stock"
