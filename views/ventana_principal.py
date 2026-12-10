from __future__ import annotations

import sys
from typing import Callable

from PyQt6 import QtCore
from PyQt6.QtCore import (
    QEvent,
    QRect,
    QRectF,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QCloseEvent,
    QColor,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPixmap,
    QShortcut,
)
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QFrame,
    QLabel,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QPushButton,
    QSystemTrayIcon,
    QWidget,
)
from qfluentwidgets import (
    FluentIcon as FIF,
    FluentWindow,
    NavigationAvatarWidget,
    PushButton as _BotonFluent,
    RoundMenu,
    NavigationItemPosition,
    Theme,
    isDarkTheme,
)


from config import ALERTAS_EN_AVISO_STOCK, OUTPUT_DIR, RECURSOS_DIR
from models.producto import Producto
from models.usuario import Usuario
from services.autenticacion import Autenticacion
from services.cierre_caja import ServicioCierre
from services.estadisticas_ventas import EstadisticasVentas
from services.gestor_anulaciones import GestorAnulaciones
from services.gestor_comercio import GestorComercio
from services.gestor_fiado import GestorFiado
from services.gestor_stock import GestorStock
from services.gestor_ventas import GestorVentas
from services.notificacion_windows import mostrar_toast
from services import preferencias
from services.turnos import ServicioTurnos
from ui.estilo_ventana import (
    aplicar_estilo_ventana,
    aplicar_titulo_oscuro_y_repintar,
    asegurar_menu_sistema,
    es_windows_10,
    instalar_filtro_titulo_oscuro,
)
from ui.estilos import (
    ESCALA_NORMAL,
    TAMANO_SMALL,
    escala,
    fuente,
)
from ui.fluent import color, conectar_tema
from ui.gestor_tema import obtener_gestor
from ui.widgets.toast import ContenidoAviso, Fila
from utils.formato import formatear_cantidad
from views.ventana_alertas import VentanaAlertas
from views.ventana_base import VentanaBase
from views.ventana_caja import VentanaCaja
from views.ventana_clientes import VentanaClientes
from views.ventana_configuracion import VentanaConfiguracion
from views.ventana_consulta import VentanaConsulta
from views.ventana_dashboard import DashboardPrincipalWidget
from views.ventana_movimientos import VentanaMovimientos
from views.ventana_productos import VentanaProductos
from views.ventana_reportes import VentanaReportes
from views.ventana_ventas import VentanaVentas

ANCHO_MINIMO_PARA_PANEL = 900
TEXTO_ALERTA_STOCK = "Sin stock o en el mínimo:"


class _BotonCompat(QPushButton):
    """Boton proxy para mantener compatibilidad con tests que inspeccionan self.ui.btn*."""

    def __init__(self, clave: str, texto: str, icono: str, accion: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(texto, parent)
        self.clave = clave
        self.accion = accion
        self.clicked.connect(accion)

    def set_activo(self, activo: bool) -> None:
        pass

    def set_colapsado(self, colapsado: bool, ancho: int) -> None:
        pass


class _UiCompat:
    """Proxy de compatibilidad para evitar roturas en código o tests que leían atributos legacy."""

    def __init__(self, ventana: VentanaPrincipal) -> None:
        self._ventana = ventana
        self.widget = QWidget()
        self.label = QLabel()
        self.horizontalLayout = QHBoxLayout()
        self.lblSeccionStock = QLabel("STOCK")
        self.lblSeccionCaja = QLabel("VENTAS Y CAJA")
        self.lblSeccionAnalisis = QLabel("REPORTES")
        self.btnProductos = _BotonCompat("productos", "Productos (F1)", "productos.png", ventana.abrir_productos)
        self.btnMovimientos = _BotonCompat("movimientos", "Movimientos (F2)", "movimientos.png", ventana.abrir_movimientos)
        self.btnAlertas = _BotonCompat("alertas", "Alertas (F3)", "alertas.png", ventana.abrir_alertas)
        self.btnReportes = _BotonCompat("reportes", "Reportes", "estadisticas.png", ventana.abrir_reportes)
        self.btnVentas = _BotonCompat("ventas", "Ventas (F4)", "ventas.png", ventana.abrir_ventas)
        self.btnCierre = _BotonCompat("cierre", "Caja (F5)", "cierre.png", ventana.abrir_cierre)
        self.btnClientes = _BotonCompat("clientes", "Clientes (F7)", "user.png", ventana.abrir_clientes)
        self.btnConsulta = _BotonCompat("consulta", "Consulta precio (F6)", "consulta.png", ventana.abrir_consulta)
        self.btnAjustes = _BotonCompat("ajustes", "Ajustes", "ajustes.png", ventana.abrir_ajustes)
        self.btnUsuario = QPushButton(ventana)
        self.btnUsuario.setFixedSize(0, 0)
        self.btnUsuario.move(-100, -100)
        self.btnUsuario.clicked.connect(ventana._al_hacer_click_usuario)


# FluentWindow tambien en Win10: barra de titulo propia integrada al tema
# (el reloj vive dentro de la title bar); la sombra DWM de Win10 se
# refuerza con aplicar_estilo_ventana. Los dialogos conservan marco nativo.
_MarcoPrincipal = FluentWindow


def _log_diag(nombre: str, texto: str) -> None:
    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        with (OUTPUT_DIR / nombre).open("a", encoding="utf-8") as archivo:
            archivo.write(texto + "\n")
    except Exception:
        pass


class VentanaPrincipal(_MarcoPrincipal, VentanaBase):
    """Ventana principal rediseñada con PyQt-Fluent-Widgets (Fluent Design Windows 11)."""

    MAXIMO_ALERTAS_EN_MENSAJE = ALERTAS_EN_AVISO_STOCK
    LADO_ICONO = 24
    LADO_BOTON_MENU = 24

    sesion_cerrada = pyqtSignal()
    _stock_cambiado = pyqtSignal()

    def __init__(
        self,
        gestor_stock: GestorStock,
        gestor_comercio: GestorComercio,
        estadisticas: EstadisticasVentas,
        cierre: ServicioCierre | None = None,
        usuario_actual: str = "",
        fiado: GestorFiado | None = None,
        gestor_ventas: GestorVentas | None = None,
        anulaciones: GestorAnulaciones | None = None,
        permiso: str = "",
        autenticacion: Autenticacion | None = None,
        turnos: ServicioTurnos | None = None,
        caja=None,
    ) -> None:
        gestor = obtener_gestor()
        if gestor is not None:
            gestor.instalar()  # antes de que FluentWindow cree sus widgets
        super().__init__()
        self._gestor_stock = gestor_stock
        self._gestor_comercio = gestor_comercio
        self._estadisticas = estadisticas
        self._cierre = cierre
        self._caja = caja
        self._usuario_actual = usuario_actual
        self._permiso = permiso
        self._cierre_controlado = False
        self._fiado = fiado
        self._gestor_ventas = gestor_ventas if gestor_ventas is not None else \
            GestorVentas(gestor_stock, estadisticas, fiado, cierre)
        self._anulaciones = anulaciones
        self._autenticacion = autenticacion
        self._turnos = turnos

        self._paginas = self.stackedWidget
        self._paginas.setAnimationEnabled(False)
        self._paginas_instanciadas: dict[str, QWidget] = {}
        self._indices: dict[str, int] = {}
        self._aviso_stock_id: int | None = None
        self._tray_icon: QSystemTrayIcon | None = None
        self._estado_aviso_stock: tuple[list[Fila], int] | None = None

        self.setWindowTitle("BetterStock")
        _icono = RECURSOS_DIR / "icono.ico"
        self.setWindowIcon(
            QIcon(str(_icono if _icono.exists() else RECURSOS_DIR / "logo_u.png"))
        )
        if isinstance(self, FluentWindow):
            self.setCustomBackgroundColor(QColor("#f8f9fa"), QColor("#181818"))
        self._aplicar_tema(preferencias.modo_oscuro())
        if es_windows_10():
            instalar_filtro_titulo_oscuro()
            aplicar_titulo_oscuro_y_repintar(self, preferencias.modo_oscuro())
        self.setMinimumSize(round(980 * escala()), 650)

        self._preparar_reloj()
        self._preparar_navegacion()
        self.navigationInterface.setMinimumExpandWidth(ANCHO_MINIMO_PARA_PANEL)
        self.navigationInterface.panel.expand(useAni=False)

        self.ui = _UiCompat(self)
        self._btn_menu = self.navigationInterface.panel.menuButton
        self._armar_boton_usuario()
        self._armar_menu_hamburguesa()

        self._conectar_atajos()

        self._timer_refuerzo = QtCore.QTimer(self)
        self._timer_refuerzo.setSingleShot(True)
        self._timer_refuerzo.timeout.connect(self._reforzar_estilo_ventana)

        self._timer_alertas = QtCore.QTimer(self)
        self._timer_alertas.setSingleShot(True)
        self._timer_alertas.timeout.connect(self.verificar_alertas)
        # Varias líneas de una venta o un recuento requieren una sola lectura.
        self._stock_cambiado.connect(self._programar_alertas)
        self._desconectar_alertas = gestor_stock.repositorio_productos.observar_cambios(
            self._stock_cambiado.emit)
        self.destroyed.connect(self._desconectar_alertas)
        self._paginas.currentChanged.connect(self._al_cambiar_pagina)
        self._timer_alertas.start(500)

    def _armar_menu_hamburguesa(self) -> None:
        panel = self.navigationInterface.panel

        panel.menuButton.clicked.disconnect(panel.toggle)
        panel.menuButton.clicked.connect(lambda: self._alternar_barra(animar=False))
        self._ignorar_release_menu = False
        panel.menuButton.setAccessibleName("Menú de navegación")
        panel.menuButton.installEventFilter(self)

    def eventFilter(self, objeto, evento):
        panel = getattr(self, "_panel_alertas", None)
        if panel is not None and panel.isVisible():
            if evento.type() == QEvent.Type.KeyPress and evento.key() == Qt.Key.Key_Escape:
                panel.hide()
                return True
            if evento.type() == QEvent.Type.MouseButtonPress:
                pos_global = evento.globalPosition().toPoint()
                en_panel = panel.geometry().contains(
                    panel.mapFromGlobal(pos_global))
                en_sector = self._btn_sector.geometry().contains(
                    self._btn_sector.mapFromGlobal(pos_global))
                if not en_panel and not en_sector:
                    panel.hide()
        if (
            evento.type() == QEvent.Type.MouseButtonRelease
            and evento.button() == Qt.MouseButton.RightButton
            and (objeto is self.titleBar or self.titleBar.isAncestorOf(objeto))
        ):
            self._mostrar_menu_titulo(evento.globalPosition().toPoint())
            return True
        if objeto is getattr(self, "_btn_menu", None):
            tipo = evento.type()
            if tipo == QEvent.Type.MouseButtonPress:
                self._ignorar_release_menu = False
            elif tipo == QEvent.Type.MouseButtonDblClick and evento.button() == Qt.MouseButton.LeftButton:
                self._ignorar_release_menu = True
                panel = self.navigationInterface.panel
                if panel.isCollapsed():
                    panel.expand(useAni=False)
                return True
            elif tipo == QEvent.Type.MouseButtonRelease and self._ignorar_release_menu:
                self._ignorar_release_menu = False
                return True
        return super().eventFilter(objeto, evento)

    def _preparar_reloj(self) -> None:
        self._reloj = QLabel(self)
        self._reloj.setFont(fuente(TAMANO_SMALL, tabular=True))
        conectar_tema(self._repintar_reloj)
        layout = self.titleBar.layout()
        layout.insertWidget(max(0, layout.count() - 1), self._reloj)
        # Sector de notificaciones en la barra (dos variantes conmutables
        # desde Ajustes): campana con contador o texto resumen.
        self._btn_sector = _BotonFluent(self.titleBar)
        self._btn_sector.setIcon(FIF.MESSAGE.icon())
        self._btn_sector.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_sector.setToolTip("Ver alertas de stock")
        self._btn_sector.clicked.connect(self._mostrar_panel_alertas)
        _idx_reloj = layout.indexOf(self._reloj)
        layout.insertWidget(_idx_reloj, self._btn_sector)
        self._btn_sector.setVisible(False)
        self.titleBar.installEventFilter(self)
        for hijo in self.titleBar.findChildren(QWidget):
            hijo.installEventFilter(self)
        self._aplicar_visibilidad_reloj()
        self._actualizar_reloj()
        temporizador = QtCore.QTimer(self)
        temporizador.setInterval(1000)
        temporizador.timeout.connect(self._actualizar_reloj)
        temporizador.start()

    def _repintar_reloj(self) -> None:
        self._reloj.setStyleSheet(f"color: {color('texto_secundario')}; padding-right: 8px;")
        self._repintar_panel_alertas()

    def _aplicar_visibilidad_reloj(self) -> None:
        if hasattr(self, "_reloj"):
            self._reloj.setVisible(preferencias.mostrar_reloj())

    def _actualizar_reloj(self) -> None:
        self._reloj.setText(QtCore.QDateTime.currentDateTime().toString("dd/MM/yyyy HH:mm"))

    @staticmethod
    def _crear_avatar_comercio(color_fondo: str = "#1E8149", tam: int = 64) -> QPixmap:
        """Genera un avatar nítido con un icono vectorial de comercio/tienda."""
        svg_tienda = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
            'stroke="#FFFFFF" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M3 21h18"/>'
            '<path d="M3 7v1.5a3 3 0 0 0 6 0V7m0 1.5a3 3 0 0 0 6 0V7m0 1.5a3 3 0 0 0 6 0V7"/>'
            '<path d="M5 21V11"/>'
            '<path d="M19 21V11"/>'
            '<path d="M9 21v-4a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v4"/>'
            '<path d="M2 7l1.5-4h17L22 7"/>'
            '</svg>'
        )
        pix = QPixmap(tam, tam)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(color_fondo)))
        p.drawEllipse(0, 0, tam, tam)
        renderer = QSvgRenderer(svg_tienda.encode("utf-8"))
        m = round(tam * 0.18)
        renderer.render(p, QRectF(m, m, tam - 2 * m, tam - 2 * m))
        p.end()
        return pix

    @staticmethod
    def _crear_avatar_icono(icono: FIF, color_fondo: str, tam: int = 48) -> QPixmap:
        pix = QPixmap(tam, tam)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(color_fondo)))
        p.drawEllipse(0, 0, tam, tam)
        svg_img = QImage(icono.path(Theme.DARK))
        m = round(tam * 0.22)
        p.drawImage(QRect(m, m, tam - 2 * m, tam - 2 * m), svg_img)
        p.end()
        return pix

    def _preparar_navegacion(self) -> None:
        self.navigationInterface.setReturnButtonVisible(False)

        nombre_tienda = "BetterStock"
        if self._gestor_comercio:
            try:
                com = self._gestor_comercio.comercio
                if com and com.nombre:
                    nombre_tienda = com.nombre
            except AttributeError:
                pass
        avatar_tienda = self._crear_avatar_comercio("#1E8149")
        self._card_tienda = NavigationAvatarWidget(nombre_tienda, avatar_tienda)
        self._card_tienda.setToolTip(f"{nombre_tienda} (Ir a Inicio)")
        self._card_tienda.setCursor(Qt.CursorShape.PointingHandCursor)
        self.navigationInterface.addWidget(
            routeKey="tienda",
            widget=self._card_tienda,
            onClick=self.mostrar_inicio,
            position=NavigationItemPosition.TOP,
        )

        self._dashboard = DashboardPrincipalWidget(
            gestor_stock=self._gestor_stock,
            estadisticas=self._estadisticas,
            fiado=self._fiado,
            usuario=self._usuario_actual or "Admin",
            parent=self,
        )
        self._dashboard.setObjectName("inicio")
        self._dashboard.solicitar_ver_ventas.connect(self._mostrar_mas_funciones)
        self._dashboard.solicitar_ver_ranking.connect(self._mostrar_mas_funciones)
        self.addSubInterface(self._dashboard, FIF.HOME, "Inicio")
        self._indices["inicio"] = 0
        self._paginas_instanciadas["inicio"] = self._dashboard

        self.navigationInterface.addSeparator(NavigationItemPosition.SCROLL)
        self.navigationInterface.addItemHeader("STOCK", NavigationItemPosition.SCROLL)
        self.navigationInterface.addItem(
            "productos", FIF.TAG, "Productos (F1)", self.abrir_productos, position=NavigationItemPosition.SCROLL
        )
        self.navigationInterface.addItem(
            "movimientos", FIF.HISTORY, "Movimientos (F2)", self.abrir_movimientos, position=NavigationItemPosition.SCROLL
        )
        self.navigationInterface.addItem(
            "alertas", FIF.RINGER, "Alertas (F3)", self.abrir_alertas, position=NavigationItemPosition.SCROLL
        )

        self.navigationInterface.addSeparator(NavigationItemPosition.SCROLL)
        self.navigationInterface.addItemHeader("VENTAS Y CAJA", NavigationItemPosition.SCROLL)
        self.navigationInterface.addItem(
            "ventas", FIF.SHOPPING_CART, "Ventas (F4)", self.abrir_ventas, position=NavigationItemPosition.SCROLL
        )
        self.navigationInterface.addItem(
            "cierre", FIF.ACCEPT_MEDIUM, "Caja (F5)", self.abrir_cierre, position=NavigationItemPosition.SCROLL
        )
        self.navigationInterface.addItem(
            "consulta", FIF.SEARCH, "Consulta precio (F6)", self.abrir_consulta, position=NavigationItemPosition.SCROLL
        )
        self.navigationInterface.addItem(
            "clientes", FIF.PEOPLE, "Clientes (F7)", self.abrir_clientes, position=NavigationItemPosition.SCROLL
        )

        self.navigationInterface.addItem(
            "theme",
            FIF.BRIGHTNESS,
            "Modo claro" if isDarkTheme() else "Modo oscuro",
            self._alternar_tema,
            selectable=False,
            position=NavigationItemPosition.BOTTOM,
        )

        etiqueta = Usuario.ETIQUETAS_PERMISO.get(self._permiso, self._permiso)
        nombre_user = f"{self._usuario_actual} ({etiqueta})" if etiqueta else (self._usuario_actual or "Usuario")
        avatar_user = self._crear_avatar_icono(FIF.PEOPLE, "#2DBC66")
        self._card_usuario = NavigationAvatarWidget(nombre_user, avatar_user)
        self.navigationInterface.addWidget(
            routeKey="usuario",
            widget=self._card_usuario,
            onClick=self._al_hacer_click_usuario,
            position=NavigationItemPosition.BOTTOM,
        )

        self.navigationInterface.addItem(
            "ajustes",
            FIF.SETTING,
            "Ajustes",
            self.abrir_ajustes,
            selectable=False,
            position=NavigationItemPosition.BOTTOM,
        )

    def _armar_boton_usuario(self) -> None:
        if not self._usuario_actual:
            self.ui.btnUsuario.hide()
            return
        self.ui.btnUsuario.show()
        etiqueta = Usuario.ETIQUETAS_PERMISO.get(self._permiso, self._permiso)
        aire = " "
        nombre = f"{aire}{self._usuario_actual}"
        texto = f"{nombre}\n{aire}{etiqueta}" if etiqueta else nombre
        self.ui.btnUsuario.setText(texto)
        self.ui.btnUsuario.setIcon(QIcon(str(RECURSOS_DIR / "iconos" / "user.png")))

    def _conectar_atajos(self) -> None:
        atajos = (
            (Qt.Key.Key_F1, self.abrir_productos),
            (Qt.Key.Key_F2, self.abrir_movimientos),
            (Qt.Key.Key_F3, self.abrir_alertas),
            (Qt.Key.Key_F4, self.abrir_ventas),
            (Qt.Key.Key_F5, self.abrir_cierre),
            (Qt.Key.Key_F6, self.abrir_consulta),
            (Qt.Key.Key_F7, self.abrir_clientes),
            (Qt.Key.Key_Escape, self.mostrar_inicio),
        )
        for tecla, destino in atajos:
            QShortcut(QKeySequence(tecla), self).activated.connect(destino)

    def _alternar_barra(self, animar: bool = True) -> None:
        panel = self.navigationInterface.panel
        if panel.isCollapsed():
            panel.expand(useAni=animar)
        else:
            panel.collapse()
            if not animar and panel.expandAni.property("expand") is False:
                # collapse() siempre anima la geometria a 48px y recien al
                # terminar pasa a COMPACT; frenar a mitad dejaba el panel
                # ancho con items compactos (columna muerta). Se salta al
                # valor final de la propia animacion antes de cerrar.
                panel.expandAni.stop()
                panel.setGeometry(panel.expandAni.endValue())
                panel._onExpandAniFinished()

    def _crear_menu_titulo(self) -> QMenu:
        # RoundMenu (Fluent), no QMenu pelado: el QMenu comun queda blanco
        # con texto claro de la paleta oscura (ilegible). Ojo: su
        # addAction espera QAction ya creada, no texto.
        menu = RoundMenu(parent=self)
        maximizada = self.isMaximized()

        def _accion(texto: str, clave: str, habilitada: bool = True) -> QAction:
            accion = QAction(texto, menu)
            accion.setData(clave)
            accion.setEnabled(habilitada)
            menu.addAction(accion)
            return accion

        _accion("Restaurar", "restaurar", maximizada)
        _accion("Mover", "mover", not maximizada)
        _accion("Tamaño", "tamano", not maximizada)
        menu.addSeparator()
        _accion("Minimizar", "minimizar")
        _accion("Maximizar", "maximizar", not maximizada)
        menu.addSeparator()
        _accion("Cerrar", "cerrar")
        return menu

    def _mostrar_menu_titulo(self, posicion) -> None:
        # En Windows se muestra el menu de sistema REAL (el del caption
        # nativo): GetSystemMenu + TrackPopupMenuEx, y el comando elegido
        # se despacha con WM_SYSCOMMAND como haria DefWindowProc. Asi el
        # clic derecho en la barra propia se comporta igual que en una
        # ventana con marco del sistema (localizacion, atajos Alt+F4...).
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                user32 = ctypes.windll.user32
                hwnd = wintypes.HWND(int(self.winId()))
                user32.GetSystemMenu.restype = ctypes.c_void_p
                user32.GetSystemMenu.argtypes = [wintypes.HWND, wintypes.BOOL]
                user32.TrackPopupMenuEx.restype = wintypes.UINT
                user32.TrackPopupMenuEx.argtypes = [
                    ctypes.c_void_p, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                    wintypes.HWND, ctypes.c_void_p,
                ]
                user32.SendMessageW.restype = ctypes.c_ssize_t
                user32.SendMessageW.argtypes = [
                    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                ]
                asegurar_menu_sistema(self)
                menu_sistema = user32.GetSystemMenu(hwnd, False)
                _log_diag(
                    "sysmenu.log",
                    f"menu={menu_sistema} estilo="
                    f"{user32.GetWindowLongPtrW(hwnd, -16):#x} pos={posicion.x()},{posicion.y()}",
                )
                if not menu_sistema:
                    estilo = user32.GetWindowLongPtrW(hwnd, -16)
                    raise RuntimeError(
                        f"GetSystemMenu devolvio None; estilo={estilo:#x}"
                    )
                if menu_sistema:
                    # TPM_RETURNCMD | TPM_RIGHTBUTTON
                    comando = user32.TrackPopupMenuEx(
                        menu_sistema, 0x0100 | 0x0002,
                        int(posicion.x()), int(posicion.y()), hwnd, None,
                    )
                    _log_diag("sysmenu.log", f"comando={comando:#x}")
                    if comando:
                        if comando in (0xF010, 0xF000):  # SC_MOVE / SC_SIZE
                            user32.ReleaseCapture()
                        user32.SendMessageW(hwnd, 0x0112, comando, 0)
                    return
            except Exception:
                try:
                    import traceback

                    from config import OUTPUT_DIR

                    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
                    (OUTPUT_DIR / "sysmenu.log").write_text(
                        traceback.format_exc(), encoding="utf-8"
                    )
                except Exception:
                    pass
        accion = self._crear_menu_titulo().exec(posicion)
        if accion is None:
            return
        clave = accion.data()
        if clave == "minimizar":
            self.showMinimized()
        elif clave == "maximizar":
            self.showMaximized()
        elif clave == "restaurar":
            self.showNormal()
        elif clave == "cerrar":
            self.close()
        elif clave == "mover":
            self._mover_por_sistema()
        elif clave == "tamano":
            self._tamano_por_sistema()

    def _mover_por_sistema(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import ctypes

            user32 = ctypes.windll.user32
            user32.ReleaseCapture()
            user32.SendMessageW(int(self.winId()), 0x0112, 0xF010, 0)  # SC_MOVE
        except Exception:
            pass

    def _tamano_por_sistema(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import ctypes

            user32 = ctypes.windll.user32
            user32.ReleaseCapture()
            # SC_SIZE | HTTOP: se redimensiona desde el borde superior,
            # que es donde nace el gesto (la propia title bar).
            user32.SendMessageW(int(self.winId()), 0x0112, 0xF003, 0)
        except Exception:
            pass

    def _aplicar_tema(self, oscuro: bool) -> None:
        gestor = obtener_gestor()
        if gestor is not None:
            gestor.aplicar(oscuro)
        if es_windows_10():
            aplicar_titulo_oscuro_y_repintar(self, oscuro)
            for ventana in QApplication.topLevelWidgets():
                if (
                    ventana is not self
                    and ventana.isWindow()
                    and ventana.isVisible()
                ):
                    aplicar_titulo_oscuro_y_repintar(ventana, oscuro)
        self._actualizar_texto_tema()

    def _actualizar_texto_tema(self) -> None:
        try:
            item = self.navigationInterface.widget("theme")
        except Exception:
            item = None
        if item is not None:
            txt = "Modo claro" if isDarkTheme() else "Modo oscuro"
            item.setText(txt)
            item.setToolTip(txt)

    def _alternar_tema(self) -> None:
        oscuro = not isDarkTheme()
        self._aplicar_tema(oscuro)
        preferencias.guardar_modo_oscuro(oscuro)

    def _marcar_activa(self, nombre: str) -> None:
        if not nombre:
            return
        if nombre in self.navigationInterface.panel.items:
            self.navigationInterface.setCurrentItem(nombre)
        else:
            # Paginas sin item propio (Reportes): ninguna queda marcada,
            # en vez de dejar seleccionada la anterior.
            for item in self.navigationInterface.panel.items.values():
                widget = getattr(item, "widget", None)
                if widget is not None and hasattr(widget, "setSelected"):
                    widget.setSelected(False)

    def showEvent(self, evento: QEvent) -> None:
        super().showEvent(evento)
        if isinstance(self, FluentWindow):
            self._aplicar_estilo_ventana()
            self._timer_refuerzo.start(120)

    def changeEvent(self, evento: QEvent) -> None:
        super().changeEvent(evento)
        if isinstance(self, FluentWindow) and evento.type() == QEvent.Type.WindowStateChange:
            self._timer_refuerzo.start(80)

    def _reforzar_estilo_ventana(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self._aplicar_estilo_ventana()

    def _aplicar_estilo_ventana(self) -> None:
        if es_windows_10():
            # Tambien maximizado: sin repintado del marco, el titulo
            # queda claro aunque el atributo inmersivo este en 1.
            aplicar_titulo_oscuro_y_repintar(self, isDarkTheme())
        if self.isMaximized():
            return
        aplicar_estilo_ventana(self)
        if es_windows_10():
            aplicar_titulo_oscuro_y_repintar(self, isDarkTheme())

    def closeEvent(self, evento: QCloseEvent) -> None:
        self._timer_refuerzo.stop()
        self._timer_alertas.stop()
        self._desconectar_alertas()
        super().closeEvent(evento)
        if self._cierre_controlado:
            return
        aplicacion = QApplication.instance()
        if aplicacion is not None:
            aplicacion.quit()
        evento.accept()

    def permitir_cierre(self) -> None:
        self._cierre_controlado = True

    def _contenedor_avisos(self) -> QWidget:
        pagina = getattr(self, "stackedWidget", None)
        return pagina if pagina is not None else self

    def _al_hacer_click_usuario(self) -> None:
        respuesta = QMessageBox.question(
            self, "Cerrar sesión",
            f"¿Cerrar la sesión de {self._usuario_actual}?")
        if respuesta == QMessageBox.StandardButton.Yes:
            self.sesion_cerrada.emit()

    def _programar_alertas(self) -> None:
        self._timer_alertas.start(0)

    def _al_cambiar_pagina(self, indice: int) -> None:
        pagina = self._paginas.widget(indice)
        if pagina is not None and pagina.objectName() in {"inicio", "productos"}:
            self._programar_alertas()

    def _mensaje_stock_nativo(self, criticos: list[Producto]) -> str:
        lineas = [
            f"• {p.nombre}: stock {formatear_cantidad(p.stock_actual)}, "
            f"mínimo {formatear_cantidad(p.stock_minimo)}"
            for p in criticos[:3]
        ]
        if len(criticos) > 3:
            lineas.append(f"+{len(criticos) - 3} más…")
        return "\n".join(lineas)

    def _refrescar_sector_notificaciones(self, criticos: int) -> None:
        if not hasattr(self, "_btn_sector"):
            return
        self._btn_sector.setVisible(criticos > 0)
        if criticos > 0:
            self._btn_sector.setText(str(criticos))
        if criticos == 0 and hasattr(self, "_panel_alertas"):
            self._panel_alertas.hide()

    def _repintar_panel_alertas(self) -> None:
        panel = getattr(self, "_panel_alertas", None)
        if panel is not None:
            panel.setStyleSheet(
                f"QFrame#panelAlertas {{ background-color: {color('fondo')}; "
                f"border: 1px solid {color('borde')}; border-radius: 10px; }}"
            )

    def _mostrar_panel_alertas(self) -> None:
        panel = getattr(self, "_panel_alertas", None)
        if panel is not None and panel.isVisible():
            panel.hide()
            return
        if panel is None:
            # Hijo de la ventana (no Popup de Qt, que se autocierea en
            # el exe): el cierre al hacer clic afuera va por eventFilter.
            panel = QFrame(self)
            panel.setObjectName("panelAlertas")
            panel.setFixedWidth(360)
            disp = QVBoxLayout(panel)
            disp.setContentsMargins(14, 12, 14, 12)
            disp.setSpacing(8)
            self._panel_titulo = QLabel(panel)
            self._panel_titulo.setFont(fuente(TAMANO_SMALL, negrita=True))
            disp.addWidget(self._panel_titulo)
            self._panel_filas = QWidget(panel)
            self._panel_filas_layout = QVBoxLayout(self._panel_filas)
            self._panel_filas_layout.setContentsMargins(0, 0, 0, 0)
            self._panel_filas_layout.setSpacing(4)
            disp.addWidget(self._panel_filas)
            ver_todas = _BotonFluent("Ver todas las alertas", panel)
            ver_todas.clicked.connect(self._al_ver_todas_alertas)
            disp.addWidget(ver_todas)
            self._panel_alertas = panel
            QApplication.instance().installEventFilter(self)
            self._repintar_panel_alertas()
        self._poblar_panel_alertas()
        panel.adjustSize()
        rect_sector = self._btn_sector.rect()
        origen_global = self._btn_sector.mapToGlobal(
            QtCore.QPoint(
                rect_sector.right() - panel.width(), rect_sector.bottom() + 6))
        panel.move(self.mapFromGlobal(origen_global))
        panel.show()
        panel.raise_()
        panel.activateWindow()

    def _poblar_panel_alertas(self) -> None:
        criticos = self._gestor_stock.productos_criticos()
        lay = self._panel_filas_layout
        while lay.count():
            item = lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._panel_titulo.setText(f"Stock crítico ({len(criticos)})")
        if not criticos:
            lay.addWidget(
                QLabel("Sin productos en stock crítico", self._panel_filas))
            return
        for p in criticos[:8]:
            etiqueta = QLabel(
                f"• {p.nombre} — stock {formatear_cantidad(p.stock_actual)}"
                f" · mínimo {formatear_cantidad(p.stock_minimo)}",
                self._panel_filas,
            )
            etiqueta.setWordWrap(True)
            lay.addWidget(etiqueta)
        if len(criticos) > 8:
            lay.addWidget(QLabel(f"+{len(criticos) - 8} más…", self._panel_filas))

    def _al_ver_todas_alertas(self) -> None:
        if hasattr(self, "_panel_alertas"):
            self._panel_alertas.hide()
        self.abrir_alertas()

    def _asegurar_tray_icon(self) -> QSystemTrayIcon:
        if self._tray_icon is None:
            icono = QSystemTrayIcon(self)
            icono.setIcon(self.windowIcon())
            icono.setToolTip("BetterStock")
            icono.activated.connect(
                lambda razon: self.abrir_alertas()
                if razon
                in (
                    QSystemTrayIcon.ActivationReason.Trigger,
                    QSystemTrayIcon.ActivationReason.DoubleClick,
                )
                else None
            )
            self._tray_icon = icono
        self._tray_icon.setVisible(True)
        return self._tray_icon

    def _mostrar_notificacion_nativa(self, titulo: str, mensaje: str) -> None:
        if not preferencias.notificaciones_nativas():
            if self._tray_icon is not None:
                self._tray_icon.setVisible(False)
            return
        try:
            mostrar_toast(titulo, mensaje)
            return
        except Exception:
            import traceback

            _log_diag("notificaciones.log", traceback.format_exc())
        icono = self._asegurar_tray_icon()
        # Recien visible, el icono puede no estar registrado todavia:
        # un turno de loop despues el showMessage ya llega a la bandeja.
        QtCore.QTimer.singleShot(
            80,
            lambda t=titulo, m=mensaje: icono.showMessage(
                t, m, QSystemTrayIcon.MessageIcon.Warning, 8000
            ),
        )

    def verificar_alertas(self) -> None:
        if not preferencias.notificaciones_nativas() and self._tray_icon is not None:
            self._tray_icon.setVisible(False)
        criticos = self._gestor_stock.productos_criticos()
        self._refrescar_sector_notificaciones(len(criticos))
        if not criticos:
            if self._aviso_stock_id is not None:
                self._host_avisos().descartar(self._aviso_stock_id)
                self._aviso_stock_id = None
            self._estado_aviso_stock = None
            return
        filas = self.armar_filas_stock(criticos, self.MAXIMO_ALERTAS_EN_MENSAJE, incluir_resumen=False)
        omitidas = len(criticos) - len(filas)
        if (filas, omitidas) == self._estado_aviso_stock:
            return
        contenido = ContenidoAviso(TEXTO_ALERTA_STOCK, filas, filas_omitidas=omitidas)
        self._estado_aviso_stock = (filas, omitidas)
        self._aviso_stock_id = self.avisar(
            "",
            titulo="Alerta de stock",
            tipo="warning",
            key="stock",
            duracion=0,
            contenido=contenido,
        )
        self._mostrar_notificacion_nativa(
            "Alerta de stock", self._mensaje_stock_nativo(criticos))

    @staticmethod
    def armar_filas_stock(criticos: list[Producto], maximo: int, *, incluir_resumen: bool = True) -> list[Fila]:
        ordenados = sorted(criticos, key=lambda p: (
            p.stock_actual > 0,
            p.stock_actual / p.stock_minimo if p.stock_minimo else 0,
            p.nombre.lower(),
        ))
        filas = [
            Fila(
                p.nombre,
                f"stock {formatear_cantidad(p.stock_actual)},"
                f" mínimo {formatear_cantidad(p.stock_minimo)}",
                p.stock_actual <= 0,
            )
            for p in ordenados[:maximo]
        ]
        if incluir_resumen and len(ordenados) > maximo:
            filas.append(Fila(f"+{len(ordenados) - maximo} más"))
        return filas

    def mostrar_inicio(self) -> None:
        self.switchTo(self._dashboard)
        self.navigationInterface.setCurrentItem("inicio")
        self._dashboard.al_mostrar()
        self._programar_alertas()

    def abrir_ajustes(self) -> None:
        if self._permiso and self._permiso != Usuario.PERMISO_ADMIN:
            self.mostrar_advertencia(
                "Acceso restringido",
                "Solo un administrador puede ingresar a Ajustes.",
            )
            return
        dialogo = VentanaConfiguracion(
            self._gestor_comercio,
            anulaciones=self._anulaciones,
            permiso=self._permiso,
            autenticacion=self._autenticacion,
        )
        if dialogo.exec():
            self._aplicar_visibilidad_reloj()
            self._actualizar_nombre_comercio()
            self.verificar_alertas()

    def _actualizar_nombre_comercio(self) -> None:
        if not self._gestor_comercio or not hasattr(self, "_card_tienda"):
            return
        try:
            com = self._gestor_comercio.comercio
            if com and com.nombre:
                self._card_tienda.setName(com.nombre)
                self._card_tienda.setToolTip(f"{com.nombre} (Ir a Inicio)")
        except Exception:
            pass

    def abrir_alertas(self) -> None:
        self._mostrar("alertas", lambda: VentanaAlertas(self._gestor_stock))

    def abrir_reportes(self) -> None:
        def fabricar() -> VentanaReportes:
            pagina = VentanaReportes(
                self._gestor_stock, self._estadisticas, self._permiso)
            return pagina

        self._mostrar("reportes", fabricar)

    def abrir_productos(self) -> None:
        self._mostrar(
            "productos",
            lambda: VentanaProductos(self._gestor_stock, self._permiso),
        )
        self._programar_alertas()

    def abrir_movimientos(self) -> None:
        def fabricar() -> VentanaMovimientos:
            pagina = VentanaMovimientos(
                self._gestor_stock,
                estadisticas=self._estadisticas,
                anulaciones=self._anulaciones,
            )
            pagina.ir_a_reportes.connect(self.abrir_reportes)
            return pagina

        self._mostrar("movimientos", fabricar)

    def abrir_ventas(self) -> None:
        def fabricar() -> VentanaVentas:
            return VentanaVentas(
                self._gestor_ventas, self._gestor_comercio,
                self._usuario_actual, self._fiado)

        self._mostrar("ventas", fabricar)

    def _mostrar_mas_funciones(self) -> None:
        self.mostrar_informacion(
            "Más funciones",
            "Para conocer más funciones, consulte el sitio web oficial de BetterStock.",
        )

    def abrir_clientes(self) -> None:
        if self._fiado is None:
            self.mostrar_advertencia(
                "Clientes", "El fiado no está disponible.")
            return
        self._mostrar(
            "clientes",
            lambda: VentanaClientes(self._fiado, self._usuario_actual),
        )

    def abrir_cierre(self) -> None:
        if self._cierre is None:
            self.mostrar_advertencia(
                "Cierre de caja", "El servicio de cierre no está disponible.")
            return
        nombre_com = ""
        if self._gestor_comercio and hasattr(self._gestor_comercio, "comercio") and self._gestor_comercio.comercio:
            nombre_com = getattr(self._gestor_comercio.comercio, "nombre", "") or ""
        self._mostrar(
            "cierre",
            lambda: VentanaCaja(
                self._cierre, self._usuario_actual, self._permiso,
                nombre_comercio=nombre_com, turnos=self._turnos, caja=self._caja),
        )

    def abrir_consulta(self) -> None:
        self._mostrar(
            "consulta",
            lambda: VentanaConsulta(self._gestor_stock, self._permiso),
        )

    def _mostrar(self, nombre: str, fabricar: Callable[[], QWidget]) -> None:
        """Muestra la página `nombre`, construyéndola con `fabricar` solo la primera vez."""
        pagina = self._paginas_instanciadas.get(nombre)
        if pagina is None:
            pagina = fabricar()
            pagina.setObjectName(nombre)
            minimo = pagina.minimumSize()
            if escala() > ESCALA_NORMAL and not minimo.isEmpty():
                pagina.setMinimumSize(round(minimo.width() * escala()), minimo.height())
            self._paginas.addWidget(pagina)
            indice = self._paginas.indexOf(pagina)
            self._indices[nombre] = indice
            self._paginas_instanciadas[nombre] = pagina
        else:
            indice = self._indices[nombre]

        refrescar = getattr(pagina, "al_mostrar", None)
        if callable(refrescar):
            refrescar()

        self._paginas.setUpdatesEnabled(False)
        try:
            self.switchTo(pagina)
        finally:
            self._paginas.setUpdatesEnabled(True)

        self._marcar_activa(nombre)

        self._enfocar(nombre, pagina)

    def _enfocar(self, nombre: str, pagina: QWidget) -> None:
        if nombre == "consulta" and isinstance(pagina, VentanaConsulta):
            pagina.ui.txtBuscar.setFocus()
            pagina.ui.txtBuscar.selectAll()
        elif nombre == "ventas" and isinstance(pagina, VentanaVentas):
            pagina.ui.txtCodigoBarras.setFocus()
        elif nombre == "productos" and isinstance(pagina, VentanaProductos):
            pagina.ui.txtBuscar.setFocus()
        elif nombre == "clientes" and isinstance(pagina, VentanaClientes):
            pagina.ui.txtBuscar.setFocus()
