from __future__ import annotations

import argparse
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from PyQt6.QtTest import QTest
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QApplication, QLabel, QWidget

from models.medio_pago import METODO_EFECTIVO, METODO_MP, METODO_TRANSFERENCIA
from models.producto import Producto
from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.cliente_repositorio import ClienteRepositorio
from repositories.cuenta_repositorio import CuentaRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from repositories.usuario_repositorio import UsuarioRepositorio
from repositories.venta_repositorio import VentaRepositorio
from models.usuario import Usuario
from services.autenticacion import Autenticacion
from services.estadisticas_ventas import EstadisticasVentas
from services.gestor_comercio import GestorComercio
from services.gestor_fiado import GestorFiado
from services.gestor_stock import GestorStock
from services.gestor_ventas import GestorVentas
from ui.estilos import aplicar_tema
from ui.widgets.boton_rodante import BotonRodante
from ui.widgets.etiqueta_rodante import EtiquetaRodante
from ui.widgets.toast import Fila, HostAvisos
from views.ventana_alertas import VentanaAlertas
from views.ventana_clientes import VentanaClientes
from views.ventana_cobro import VentanaCobro
from views.ventana_consulta import VentanaConsulta
from views.ventana_detalle_venta import VentanaDetalleVenta
from views.ventana_login import VentanaLogin
from views.ventana_movimientos import VentanaMovimientos
from views.ventana_principal import VentanaPrincipal
from views.ventana_productos import VentanaProductos
from views.ventana_reportes import VentanaReportes
from views.ventana_ventas import VentanaVentas

TAMANO_VENTANA = (1000, 700)
MARGEN_BOTON = 16

PRODUCTOS = (
    Producto(codigo="1001", nombre="Tomate perita", categoria="Verdura",
             unidad_medida="kg", precio_costo=850.0, precio_venta=1450.0,
             stock_actual=48, stock_minimo=10),
    Producto(codigo="1002", nombre="Papa blanca", categoria="Verdura",
             unidad_medida="kg", precio_costo=600.0, precio_venta=1100.0,
             stock_actual=120, stock_minimo=25),
    Producto(codigo="1003", nombre="Leche entera 1L", categoria="Lácteos",
             unidad_medida="u", precio_costo=1200.0, precio_venta=2100.5,
             stock_actual=6, stock_minimo=12),
    Producto(codigo="1004", nombre="Pan de molde", categoria="Panadería",
             unidad_medida="u", precio_costo=2100.0, precio_venta=3800.0,
             stock_actual=24, stock_minimo=5),
)


def _ambiente(carpeta: Path, datos_extremos: bool = False):
    base = carpeta / "verificacion.db"
    stock = GestorStock(
        ProductoRepositorio(base),
        MovimientoRepositorio(base),
        CategoriaRepositorio(base),
    )
    stock.inicializar()
    for producto in PRODUCTOS:
        stock.guardar_producto(producto)
    if datos_extremos:
        stock.guardar_producto(Producto(
            codigo="9999", nombre="Repuesto industrial de nombre largo para mostrador y depósito",
            categoria="Repuestos", precio_costo=1.0, precio_venta=Producto.PRECIO_MAXIMO,
            stock_actual=10,
        ))
    estadisticas = EstadisticasVentas(VentaRepositorio(base))
    estadisticas.inicializar()
    fiado = GestorFiado(ClienteRepositorio(base), CuentaRepositorio(base))
    fiado.inicializar()
    for nombre, telefono, limite in (
        ("María González", "1166666666", 50000.0),
        ("Juan Pérez", "1177777777", 25000.0),
    ):
        fiado.guardar_cliente(nombre, telefono, limite)
    autenticacion = Autenticacion(UsuarioRepositorio(base))
    autenticacion.inicializar()
    autenticacion.crear_usuario(
        "captura", "clave-captura", Usuario.PERMISO_ADMIN)
    comercio = GestorComercio.__new__(GestorComercio)
    return stock, estadisticas, fiado, autenticacion, comercio


def _ventas_historicas(stock: GestorStock, estadisticas: EstadisticasVentas,
                       fiado: GestorFiado) -> tuple[GestorVentas, object]:
    hoy = date.today()
    historial = (
        (hoy, "1001", 2, METODO_EFECTIVO),
        (hoy, "1004", 1, METODO_EFECTIVO),
        (hoy - timedelta(days=1), "1002", 3, METODO_TRANSFERENCIA),
        (hoy - timedelta(days=2), "1003", 2, METODO_MP),
    )
    comprobante = None
    for fecha, codigo, cantidad, medio in historial:
        ventas = GestorVentas(stock, estadisticas, fiado)
        ventas.agregar_producto(codigo)
        ventas.venta.items[0].cantidad = cantidad
        comprobante = ventas.cobrar(fecha, medio_pago=medio, usuario="cajero")
    return GestorVentas(stock, estadisticas, fiado), comprobante


def _ancho_disponible(widget: QWidget) -> int:
    if isinstance(widget, BotonRodante):
        icono = (widget.iconSize().width() + 4) if not widget.icon().isNull() else 0
        return widget.width() - icono - MARGEN_BOTON
    return widget.width()


def _revisar_etiqueta(etiqueta: QLabel, problemas: list[str], detalle: list[str]) -> None:
    if not etiqueta.isVisible() or etiqueta.wordWrap() or etiqueta.__class__.__name__ == "AvatarWidget":
        return
    texto = etiqueta.text().strip()
    if not texto or "<" in texto and ">" in texto:
        return
    ancho = QFontMetrics(etiqueta.font()).boundingRect(texto).width()
    disponible = etiqueta.width()
    if ancho > disponible:
        problemas.append(
            f"{etiqueta.objectName() or etiqueta.__class__.__name__}: "
            f"texto de {ancho}px en {disponible}px -> {texto!r}")
    detalle.append(
        f"    {etiqueta.objectName() or etiqueta.__class__.__name__}: "
        f"{ancho}px en {disponible}px -> {texto!r}")


def _revisar_rodante(widget: BotonRodante | EtiquetaRodante, problemas: list[str],
                     detalle: list[str]) -> None:
    if not widget.isVisible():
        return
    texto = widget.text()
    if not texto or widget.width() <= 0:
        return
    metricas = QFontMetrics(widget.font())
    ancho = metricas.boundingRect(texto).width()
    disponible = _ancho_disponible(widget)
    if ancho > disponible:
        problemas.append(
            f"{widget.objectName() or widget.__class__.__name__}: "
            f"texto de {ancho}px en {disponible}px disponibles -> {texto!r}")
    alto_necesario = metricas.height()
    if isinstance(widget, EtiquetaRodante):
        alto_necesario = widget._alto_caja(metricas)
    if alto_necesario > widget.height():
        problemas.append(
            f"{widget.objectName() or widget.__class__.__name__}: "
            f"texto de {alto_necesario}px de alto en {widget.height()}px disponibles "
            f"-> {texto!r}")
    detalle.append(
        f"    {widget.objectName() or widget.__class__.__name__}: "
        f"{ancho}px en {disponible}px -> {texto!r}")


def _revisar(ventana: QWidget, problemas: list[str], detalle: list[str]) -> None:
    for etiqueta in ventana.findChildren(QLabel):
        _revisar_etiqueta(etiqueta, problemas, detalle)
    for rodante in ventana.findChildren(BotonRodante) + ventana.findChildren(EtiquetaRodante):
        _revisar_rodante(rodante, problemas, detalle)


def _revisar_filas_aviso(shell: QWidget, problemas: list[str], detalle: list[str]) -> int:
    visibles = [fila for fila in shell.findChildren(QWidget, "filaAviso") if fila.isVisible()]
    anterior = -1
    for fila in visibles:
        caja = fila.rect().translated(fila.mapTo(shell, fila.rect().topLeft()))
        if not shell.rect().contains(caja) or caja.top() <= anterior:
            problemas.append("aviso de stock: una fila pisa otra o queda fuera del panel")
        anterior = caja.bottom()
        nombre = fila.findChild(QLabel, "nombreFila")
        badge = fila.findChild(QLabel, "badgeFila")
        if nombre is None or badge is None:
            problemas.append("aviso de stock: falta el nombre o la insignia de una fila")
            continue
        if nombre.geometry().intersects(badge.geometry()):
            problemas.append(f"aviso de stock: el nombre y la insignia se pisan -> {nombre.text()!r}")
        for etiqueta in (nombre, badge):
            if not fila.rect().contains(etiqueta.geometry()):
                problemas.append(f"aviso de stock: texto fuera de su fila -> {etiqueta.text()!r}")
            _revisar_etiqueta(etiqueta, problemas, detalle)
    return len(visibles)


def _revisar_aviso_stock(problemas: list[str], detalle: list[str]) -> None:
    padre = QWidget()
    padre.resize(800, 620)
    padre.show()
    host = HostAvisos(padre, reduced_motion=True)
    filas = [
        Fila("Yogur Bebible Ilolay Vainilla 1 L", "stock 3, mínimo 6", False),
        Fila("ProductoSinEspaciosIdentificadorExtremadamenteLargo" * 2,
             "stock 0, mínimo 999999999", True),
        Fila("Harina 000 x 25 kg", "stock 1, mínimo 3", False),
    ]
    titulo = "Alerta de stock"
    intro = "Sin stock o en el mínimo:"
    try:
        identificador = host.mostrar(titulo=titulo, tipo="warning", duracion=0,
                                     key="stock-verificador", filas=filas, intro=intro)
        QTest.qWait(50)
        if len(host.avisos) != 1:
            problemas.append("aviso de stock: no se mostró el aviso inicial")
            return
        aviso = host.avisos[0]
        if _revisar_filas_aviso(aviso.shell, problemas, detalle) != len(filas):
            problemas.append("aviso de stock: no se mostraron las tres filas iniciales")

        padre.resize(540, 420)
        filas.extend(Fila(f"Producto extra {i}", "stock 0, mínimo 4", True) for i in range(9))
        actualizado = host.mostrar(titulo=titulo, tipo="warning", duracion=0,
                                    key="stock-verificador", filas=filas, intro=intro)
        QTest.qWait(50)
        if actualizado != identificador or host.avisos != [aviso]:
            problemas.append("aviso de stock: el refresco no conservó el aviso existente")
            return

        shell = aviso.shell
        if not padre.rect().contains(aviso.geometry()) or shell.height() > padre.height() * 0.8:
            problemas.append("aviso de stock: el aviso se sale de la ventana o tapa más del 80 %")
        etiqueta_titulo = aviso.findChild(QLabel, "titulo")
        etiqueta_intro = next((etiqueta for etiqueta in aviso.findChildren(QLabel)
                               if etiqueta.text() == intro and etiqueta.isVisible()), None)
        if etiqueta_titulo is None or etiqueta_intro is None:
            problemas.append("aviso de stock: falta el título o la introducción")
        else:
            y_titulo = etiqueta_titulo.mapTo(aviso, etiqueta_titulo.rect().bottomLeft()).y()
            y_intro = etiqueta_intro.mapTo(aviso, etiqueta_intro.rect().topLeft()).y()
            if not 1 <= y_intro - y_titulo <= 14:
                problemas.append("aviso de stock: el título y la introducción se pisan o se separan de más")
            for etiqueta in (etiqueta_titulo, etiqueta_intro):
                if etiqueta.contentsRect().height() < QFontMetrics(etiqueta.font()).height():
                    problemas.append(f"aviso de stock: texto recortado de alto -> {etiqueta.text()!r}")

        visibles = _revisar_filas_aviso(shell, problemas, detalle)
        resumen = aviso.findChild(QLabel, "resumenFilas")
        if not visibles:
            problemas.append("aviso de stock: no quedó ninguna fila visible")
        if visibles < len(filas) and (
            resumen is None or not resumen.isVisible()
            or resumen.contentsRect().height() < QFontMetrics(resumen.font()).height()
            or resumen.text() != f"+{len(filas) - visibles} más"
        ):
            problemas.append("aviso de stock: faltan filas sin un resumen visible")
        detalle.append(f"    aviso de stock: {visibles}/{len(filas)} filas, "
                       f"panel de {shell.width()}×{shell.height()}px en {padre.width()}×{padre.height()}px")
    finally:
        host.descartar_todos()
        padre.close()


def _argumentos(argumentos: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verifica recortes de texto en pantallas de BetterStock.")
    parser.add_argument("--minimo", action="store_true", help="usa el tamaño mínimo de cada ventana")
    parser.add_argument("--tactil", action="store_true", help="activa la escala táctil 1,5 antes de abrir ventanas")
    parser.add_argument("--dpi-125", action="store_true", help="simula escala Qt de pantalla al 125 %%")
    parser.add_argument("--datos-extremos", action="store_true", help="incluye nombre largo y precio máximo")
    return parser.parse_args(argumentos)


def _ajustar_tamano(ventana: QWidget, minimo: bool) -> None:
    if not minimo:
        ventana.resize(*TAMANO_VENTANA)
        return
    ventana.ensurePolished()
    disposicion = ventana.layout()
    if disposicion is not None:
        disposicion.activate()
    tamano = ventana.minimumSize().expandedTo(ventana.minimumSizeHint())
    if not tamano.isEmpty():
        ventana.resize(tamano)


def main() -> int:
    # La consola de Windows imprime en cp1252: sin esto, cualquier texto
    # fuera de ese mapa (p. ej. el "✕" de cerrar) rompe el informe.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = _argumentos()
    if args.dpi_125:
        os.environ["QT_SCALE_FACTOR"] = "1.25"
    aplicacion = QApplication(sys.argv[:1])
    aplicar_tema(aplicacion, escala=1.5 if args.tactil else 1.0)
    print(f"escenario: mínimo={args.minimo}, táctil={args.tactil}, "
          f"escala Qt={os.environ.get('QT_SCALE_FACTOR', 'normal')}, extremos={args.datos_extremos}")
    problemas: list[str] = []
    detalle: list[str] = []

    with tempfile.TemporaryDirectory() as temporal:
        stock, estadisticas, fiado, autenticacion, comercio = _ambiente(Path(temporal), args.datos_extremos)
        ventas, comprobante = _ventas_historicas(stock, estadisticas, fiado)
        ventas.agregar_producto("1001")
        ventas.agregar_producto("1004")
        if args.datos_extremos:
            ventas.agregar_producto("9999")

        principal = VentanaPrincipal(stock, comercio, estadisticas, None, "cajero", fiado)
        _ajustar_tamano(principal, args.minimo)
        principal.show()
        QTest.qWait(1500)
        aplicacion.processEvents()
        print("principal")
        _revisar(principal, problemas, detalle)

        ventana_ventas = VentanaVentas(ventas, comercio, "cajero", fiado)
        _ajustar_tamano(ventana_ventas, args.minimo)
        ventana_ventas.show()
        ventana_ventas.al_mostrar()
        QTest.qWait(1500)
        aplicacion.processEvents()
        print("ventas")
        _revisar(ventana_ventas, problemas, detalle)

        ventanas = {
            "cobro": lambda: VentanaCobro(ventas.venta, fiado),
            "productos": lambda: VentanaProductos(stock),
            "consulta": lambda: VentanaConsulta(stock),
            "login": lambda: VentanaLogin(autenticacion),
            "clientes": lambda: VentanaClientes(fiado, "cajero"),
            "movimientos": lambda: VentanaMovimientos(stock),
            "reportes": lambda: VentanaReportes(stock),
            "alertas": lambda: VentanaAlertas(stock),
            "detalle_venta": lambda: VentanaDetalleVenta(comprobante),
        }
        for nombre, constructor in ventanas.items():
            ventana = constructor()
            _ajustar_tamano(ventana, args.minimo)
            ventana.show()
            QTest.qWait(1500)
            aplicacion.processEvents()
            print(nombre)
            _revisar(ventana, problemas, detalle)
            ventana.hide()

    print("aviso de stock")
    _revisar_aviso_stock(problemas, detalle)

    print("medidas")
    for linea in detalle:
        print(linea)
    if problemas:
        print("TEXTOS CORTADOS:")
        for problema in problemas:
            print(f"  - {problema}")
        return 1
    print("OK: ningun texto queda cortado")
    return 0


if __name__ == "__main__":
    # El teardown de Qt se cuelga con un segment fault: se sale sin limpiar.
    codigo = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(codigo)
