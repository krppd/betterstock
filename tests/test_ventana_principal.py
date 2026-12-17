from __future__ import annotations

import pytest
from PyQt6.QtCore import QThreadPool, Qt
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


def test_marco_y_refuerzo_segun_el_sistema(principal) -> None:
    from qfluentwidgets import FluentWindow

    principal.show()
    QApplication.processEvents()
    assert isinstance(principal, FluentWindow)
    assert principal.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert principal._timer_refuerzo.isActive()

    principal.permitir_cierre()
    principal.close()
    assert not principal._timer_refuerzo.isActive()


def test_event_filter_ignora_eventos_de_qwindow(principal) -> None:
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent, QWindow

    evento = QMouseEvent(
        QEvent.Type.MouseButtonRelease, QPointF(10, 10), QPointF(10, 10),
        Qt.MouseButton.RightButton, Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier,
    )
    assert principal.eventFilter(QWindow(), evento) is False


def test_menu_titulo_acciones_y_habilitacion(principal) -> None:
    menu = principal._crear_menu_titulo()
    textos = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert textos == [
        "Restaurar", "Mover", "Tamaño", "Minimizar", "Maximizar", "Cerrar",
    ]
    por_texto = {a.text(): a for a in menu.actions() if not a.isSeparator()}
    if principal.isMaximized():
        assert por_texto["Restaurar"].isEnabled()
        assert not por_texto["Mover"].isEnabled()
    else:
        assert not por_texto["Restaurar"].isEnabled()
        assert por_texto["Mover"].isEnabled()
        assert por_texto["Maximizar"].isEnabled()


def test_click_en_bandeja_abre_alertas(principal, monkeypatch) -> None:
    from PyQt6.QtWidgets import QSystemTrayIcon

    icono = principal._asegurar_tray_icon()
    abiertas = []
    monkeypatch.setattr(principal, "abrir_alertas", lambda: abiertas.append(True))
    icono.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
    assert abiertas == [True]


def test_sector_por_defecto_y_panel_de_alertas(principal) -> None:
    principal.show()
    QApplication.processEvents()
    principal._refrescar_sector_notificaciones(2)
    assert principal._btn_sector.isVisible()
    assert principal._btn_sector.text() == "2"

    principal._mostrar_panel_alertas()
    QApplication.processEvents()
    panel = principal._panel_alertas
    assert panel.isVisible()
    assert principal._panel_titulo.text().startswith("Stock crítico")
    panel.hide()

    principal._refrescar_sector_notificaciones(0)
    assert not principal._btn_sector.isVisible()


def test_panel_de_alertas_muestra_tarjetas_diferenciadas(principal, monkeypatch):
    from models.producto import Producto
    from ui.widgets.toast import Aviso

    criticos = [
        Producto(codigo=str(numero), nombre=f"Producto {numero}", stock_actual=numero, stock_minimo=8)
        for numero in range(6)
    ]
    monkeypatch.setattr(principal._gestor_stock, "productos_criticos", lambda: criticos)
    principal._mostrar_panel_alertas()

    layout = principal._panel_filas_layout
    tarjetas = [layout.itemAt(indice).widget() for indice in range(5)]
    assert all(isinstance(tarjeta, Aviso) for tarjeta in tarjetas)
    assert [tarjeta._tipo for tarjeta in tarjetas] == ["warning", "info", "info", "info", "info"]
    assert tarjetas[0]._tokens["borde"] != tarjetas[1]._tokens["borde"]
    assert layout.spacing() == 8
    assert layout.count() == 6
    assert layout.itemAt(5).widget().text() == "+1 más…"
    principal._repintar_panel_alertas()
    assert tarjetas[0]._tipo == "warning"
    assert tarjetas[1]._tipo == "info"
    destino = []
    monkeypatch.setattr(principal, "abrir_alertas", lambda: destino.append("F3"))
    principal._panel_alertas.layout().itemAt(2).widget().click()
    assert destino == ["F3"]
    assert principal._panel_alertas.isHidden()


def test_sector_relee_la_preferencia_y_cierra_el_panel(principal):
    from services import preferencias

    principal.show()
    QApplication.processEvents()
    for modo, visible, texto in (("texto", True, "2"), ("icono", True, ""), ("oculto", False, "")):
        assert preferencias.guardar_sector_notificaciones_barra(modo)
        principal._refrescar_sector_notificaciones(2)
        assert principal._btn_sector.isVisible() is visible
        assert principal._btn_sector.text() == texto
        if modo == "icono":
            principal._btn_sector.click()
            assert principal._panel_alertas.isVisible()
    assert principal._panel_alertas.isHidden()


def test_sector_oculto_mantiene_avisos_y_notificaciones(principal, monkeypatch):
    from models.producto import Producto
    from services import preferencias

    assert preferencias.guardar_sector_notificaciones_barra("oculto")
    critico = Producto(codigo="1", nombre="Café", stock_minimo=3)
    monkeypatch.setattr(principal._gestor_stock, "productos_criticos", lambda: [critico])
    nativas = []
    monkeypatch.setattr(principal, "_mostrar_notificacion_nativa", lambda *args: nativas.append(args))
    principal.verificar_alertas()
    assert principal._btn_sector.isHidden()
    assert len(principal._host_avisos().cola.items) == 1
    assert len(nativas) == 1 and "Café" in nativas[0][1]


def test_atajos_de_funciones_terminan_en_f7(principal) -> None:
    teclas = {atajo.key().toString() for atajo in principal.findChildren(QShortcut)}
    assert {f"F{numero}" for numero in range(1, 8)} <= teclas
    assert "F8" not in teclas
    assert principal.navigationInterface.widget("clientes") is not None


def test_ver_mas_del_dashboard_muestra_mas_funciones(principal, monkeypatch) -> None:
    avisos: list[tuple[str, str]] = []
    monkeypatch.setattr(
        principal, "mostrar_informacion",
        lambda titulo, mensaje: avisos.append((titulo, mensaje)))

    principal._dashboard.solicitar_ver_ventas.emit()
    principal._dashboard.solicitar_ver_ranking.emit()
    pagina = principal.stackedWidget.currentWidget()
    cantidad = principal.stackedWidget.count()
    asistente = principal.navigationInterface.widget("asistente")
    assert asistente is not None
    asistente.clicked.emit(True)

    assert avisos == [(
        "Más funciones",
        "Para conocer más funciones, consulte el sitio web oficial de BetterStock.",
    )] * 3
    assert principal.stackedWidget.currentWidget() is pagina
    assert principal.stackedWidget.count() == cantidad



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


def test_cobro_actualiza_una_sola_alerta_y_la_reposicion_la_retira(principal, monkeypatch):
    from types import SimpleNamespace

    from models.producto import Producto
    from PyQt6.QtWidgets import QPushButton

    principal.show()
    stock = principal._gestor_stock
    for codigo in ("Yerba", "Mate"):
        stock.guardar_producto(Producto(
            codigo=codigo, nombre=codigo, precio_venta=10, stock_actual=3, stock_minimo=2))

    principal.abrir_ventas()
    ventas = principal._paginas.currentWidget()
    monkeypatch.setattr(ventas, "_pedir_cobro", lambda *_: SimpleNamespace(
        pagos=(), resultado=("Efectivo", 20, "", ""), total_cobrar=20))
    monkeypatch.setattr(ventas, "_resolver_impresion", lambda: None)
    for codigo in ("Yerba", "Mate"):
        ventas.ui.txtCodigoBarras.setText(codigo)
        ventas.agregar_producto()
    assert QThreadPool.globalInstance().waitForDone(3000)
    visitas = []
    consulta = stock.productos_criticos

    def consultar():
        visitas.append(1)
        return consulta()

    monkeypatch.setattr(stock, "productos_criticos", consultar)
    ventas.cobrar_venta()
    QApplication.processEvents()
    assert visitas == [1]
    host = principal._host_avisos()
    item, = host.cola.items
    assert [fila.nombre for fila in item.contenido._filas] == ["Mate", "Yerba"]
    assert not item.contenido.findChildren(QPushButton)
    assert item.posicion == "top-right"
    principal.abrir_productos()
    productos = principal._paginas.currentWidget()
    assert productos.objectName() == "productos"
    monkeypatch.setattr("views.ventana_productos.pedir_cantidad", lambda *a, **k: (5, True))
    productos.ui.tblProductos.selectRow(0)
    productos.btnReponer.click()
    QApplication.processEvents()
    actualizado, = host.cola.items
    assert actualizado.id == item.id
    assert len(actualizado.contenido._filas) == 1
    productos.ui.tblProductos.selectRow(1)
    productos.btnReponer.click()
    QApplication.processEvents()
    assert principal._aviso_stock_id is None
    assert not any(not i.closing and i.key == "stock" for i in host.cola.items)


def test_alerta_relee_dashboard_y_productos_sin_reabrir_un_aviso_descartado(principal):
    from models.producto import Producto

    otro = ProductoRepositorio(principal._gestor_stock.repositorio_productos.ruta_archivo)
    otro.guardar(Producto(codigo="9002", nombre="Harina", stock_actual=1, stock_minimo=1))
    principal.abrir_productos()
    QApplication.processEvents()
    host = principal._host_avisos()
    aviso, = host.cola.items
    host.descartar(aviso.id)
    principal.mostrar_inicio()
    QApplication.processEvents()
    assert not any(not i.closing for i in host.cola.items)
    otro.guardar(Producto(codigo="9002", nombre="Harina", stock_actual=0, stock_minimo=1))
    principal.abrir_productos()
    QApplication.processEvents()
    activo, = [i for i in host.cola.items if not i.closing]
    assert activo.contenido._filas[0].critico


def test_alerta_refleja_importacion_y_deshacer(principal, tmp_path, monkeypatch):
    from services.backup import ServicioBackup
    from views.importador_productos import ImportadorProductos

    monkeypatch.setattr(ServicioBackup, "directorio_backups", lambda _: tmp_path / "backups")
    principal.abrir_productos()
    QApplication.processEvents()
    servicio = principal._paginas.currentWidget()._obtener_servicio_importacion()
    archivo = tmp_path / "catalogo.csv"
    archivo.write_text("Codigo;Nombre;Precio\nA1;Azucar;150\n", encoding="utf8")
    asistente = ImportadorProductos(servicio, parent=principal)
    asistente.cargar_archivo(archivo)
    asistente.siguiente()
    asistente.siguiente()
    asistente.importar()
    QApplication.processEvents()
    item, = principal._host_avisos().cola.items
    assert item.contenido._filas[0].nombre == "Azucar"
    assert servicio.deshacer()
    QApplication.processEvents()
    assert principal._aviso_stock_id is None
    asistente.deleteLater()


def test_recuento_dispara_alerta_sin_cambiar_de_pagina(principal, monkeypatch):
    from models.producto import Producto
    from views.ventana_recuento import VentanaRecuento

    stock = principal._gestor_stock
    stock.guardar_producto(Producto(codigo="7", nombre="Arroz", stock_actual=5, stock_minimo=1))
    principal.abrir_productos()
    QApplication.processEvents()
    assert principal._aviso_stock_id is None
    productos = principal._paginas.currentWidget()
    recuento = VentanaRecuento(stock, productos)
    recuento.tabla.item(0, recuento.COLUMNA_CONTADO).setText("1")
    monkeypatch.setattr(recuento, "confirmar", lambda *_: True)
    recuento.btnAplicar.click()
    QApplication.processEvents()
    item, = principal._host_avisos().cola.items
    assert item.contenido._filas[0].badge == "stock 1, mínimo 1"
    assert principal._paginas.currentWidget() is productos
    recuento.deleteLater()


def test_alerta_combina_el_limite_de_stock_y_el_espacio_tactil(principal, monkeypatch):
    from models.producto import Producto
    from ui.widgets.toast import contenido

    monkeypatch.setattr(contenido, "escala_activa", lambda: 1.5)
    productos = [Producto(codigo=str(i), nombre=f"Yerba {i:02}", stock_minimo=2)
                 for i in range(20)]
    monkeypatch.setattr(principal._gestor_stock, "productos_criticos", lambda: productos)
    principal.verificar_alertas()
    host = principal._host_avisos()
    item, = host.cola.items

    def comprobar_aviso(item, total, alto):
        aviso = item.contenido
        aviso.distribuir(360, alto)
        visibles = sum(not r.isHidden() for r in aviso._renglones)
        assert all(f.badge for f in aviso._filas)
        assert not aviso._resumen.isHidden()
        assert aviso._resumen.text() == f"+{total - visibles} más"
        return visibles

    assert comprobar_aviso(item, 20, 800) == principal.MAXIMO_ALERTAS_EN_MENSAJE
    assert 0 < comprobar_aviso(item, 20, 200) < principal.MAXIMO_ALERTAS_EN_MENSAJE
    productos.append(Producto(codigo="21", nombre="Zanahoria", stock_minimo=1))
    principal.verificar_alertas()
    nuevo, = host.cola.items
    assert nuevo.id == item.id
    comprobar_aviso(nuevo, 21, 200)


def test_reloj_se_alinea_al_minuto_y_se_detiene_al_ocultarse(principal, monkeypatch):
    from PyQt6 import QtCore

    from services import preferencias

    monkeypatch.setattr(preferencias, "mostrar_reloj", lambda: True)
    principal._aplicar_visibilidad_reloj()
    reloj = principal._timer_reloj
    assert not reloj.isActive()
    principal.show()
    assert reloj.isActive() and reloj.isSingleShot()
    ahora = QtCore.QDateTime.fromString("16/11/2026 23:59:46.250", "dd/MM/yyyy HH:mm:ss.zzz")
    with monkeypatch.context() as parche:
        parche.setattr(QtCore.QDateTime, "currentDateTime", lambda: ahora)
        principal._actualizar_reloj()
    assert principal._reloj.text() == "16/11/2026 23:59"
    assert reloj.interval() == 13_750
    principal.hide()
    assert not reloj.isActive()
    principal.show()
    assert reloj.isActive()
    monkeypatch.setattr(preferencias, "mostrar_reloj", lambda: False)
    principal._aplicar_visibilidad_reloj()
    assert not reloj.isActive()
