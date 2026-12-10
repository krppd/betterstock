from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtGui import QIcon
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QDialog

from config import DATA_DIR, OUTPUT_DIR, RECURSOS_DIR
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
from services.turnos import ServicioTurnos
from services.gestor_anulaciones import GestorAnulaciones, registrar_servicio
from services.gestor_comercio import GestorComercio
from services.gestor_fiado import GestorFiado
from services.gestor_stock import GestorStock
from services.gestor_ventas import GestorVentas
from services.preferencias import ESCALA_NORMAL, escala_modo_tactil
from ui.compat_fluent import aplicar_parches
from ui.estilos import aplicar_escala, escala
from ui.gestor_tema import GestorTema
from ui.estilo_ventana import es_windows_10, instalar_filtro_titulo_oscuro
from ui.scroll_suave import instalar_scroll_suave
from views.ventana_configuracion import VentanaConfiguracion
from views.ventana_login import VentanaLogin
from views.ventana_primer_usuario import VentanaPrimerUsuario
from views.ventana_principal import VentanaPrincipal


_SERVIDOR_LOCAL = "BetterStockPOS"


def _accion_desde_argumentos(argumentos: list[str]) -> str | None:
    for arg in argumentos:
        if arg.startswith("bs://") or arg.startswith("betterstock://"):
            destino = arg.split("://", 1)[1].strip("/")
            return destino or "activar"
    return None


class Aplicacion:

    def __init__(self, argumentos: list[str], carpeta_datos: Path = DATA_DIR) -> None:
        if sys.platform == "win32":
            try:
                import ctypes

                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                    "BetterStock.POS"
                )
            except Exception:
                pass
        self._qt = QApplication(argumentos)
        self._accion_pendiente: str | None = _accion_desde_argumentos(argumentos)
        self._servidor_local: QLocalServer | None = None
        if self._detectar_instancia_previa():
            # Segunda instancia: ya activo a la primera por socket; salir
            # antes de inicializar repos y servicios.
            raise SystemExit(0)
        self._iniciar_servidor_local()
        _icono = RECURSOS_DIR / "icono.ico"
        self._qt.setWindowIcon(
            QIcon(str(_icono if _icono.exists() else RECURSOS_DIR / "logo_u.png"))
        )
        aplicar_parches()
        if es_windows_10():
            # Desde el arranque: login, primer usuario y configuracion
            # inicial tambien son ventanas con marco nativo.
            instalar_filtro_titulo_oscuro()
        # La escala debe quedar fija antes de crear ventanas: cambiar el QSS
        # global con widgets vivos (login) hacía segfault en xcb.
        aplicar_escala(escala_modo_tactil())
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        self._gestor_tema = GestorTema(self._qt)
        self._gestor_tema.instalar()
        instalar_scroll_suave(self._qt)
        self._gestor_stock = GestorStock(
            ProductoRepositorio(carpeta_datos / "betterstock.db"),
            MovimientoRepositorio(carpeta_datos / "betterstock.db"),
            CategoriaRepositorio(carpeta_datos / "betterstock.db"),
        )
        self._autenticacion = Autenticacion(UsuarioRepositorio(carpeta_datos / "betterstock.db"))
        self._gestor_comercio = GestorComercio(ComercioRepositorio(carpeta_datos / "betterstock.db"))
        self._estadisticas = EstadisticasVentas(VentaRepositorio(carpeta_datos / "betterstock.db"))
        self._fiado = GestorFiado(
            ClienteRepositorio(carpeta_datos / "betterstock.db"),
            CuentaRepositorio(carpeta_datos / "betterstock.db"))
        self._cierre = ServicioCierre(
            self._estadisticas, CierreRepositorio(carpeta_datos / "betterstock.db"),
            self._fiado)
        self._turnos = ServicioTurnos(
            TurnoRepositorio(carpeta_datos / "betterstock.db"),
            VentaRepositorio(carpeta_datos / "betterstock.db"),
            CuentaRepositorio(carpeta_datos / "betterstock.db"))
        self._caja_repo = CajaMovimientoRepositorio(carpeta_datos / "betterstock.db")
        self._caja = ServicioCaja(
            self._caja_repo,
            cierres=self._cierre,
            turnos=self._turnos,
            codigos=CodigoRepositorio(carpeta_datos / "betterstock.db"),
        )
        self._cierre.caja = self._caja
        self._turnos.caja = self._caja
        self._gestor_ventas = GestorVentas(
            self._gestor_stock, self._estadisticas, self._fiado, self._cierre)
        self._anulaciones = GestorAnulaciones(
            self._gestor_ventas, CodigoRepositorio(carpeta_datos / "betterstock.db"))
        self._ventana_principal: VentanaPrincipal | None = None
        self._carpeta_datos = carpeta_datos

        self._gestor_stock.inicializar()
        self._autenticacion.inicializar(sembrar_iniciales=False)
        self._gestor_comercio.inicializar()
        self._estadisticas.inicializar()
        self._fiado.inicializar()
        self._cierre.inicializar()
        self._turnos.inicializar()
        self._caja.inicializar()
        self._anulaciones.inicializar()
        registrar_servicio(self._anulaciones)

    def _detectar_instancia_previa(self) -> bool:
        socket = QLocalSocket(self._qt)
        socket.connectToServer(_SERVIDOR_LOCAL)
        if not socket.waitForConnected(300):
            socket.deleteLater()
            return False
        socket.write((self._accion_pendiente or "activar").encode())
        socket.waitForBytesWritten(500)
        socket.disconnectFromServer()
        socket.deleteLater()
        return True

    def _iniciar_servidor_local(self) -> None:
        servidor = QLocalServer(self._qt)
        servidor.newConnection.connect(self._al_recibir_instancia)
        if not servidor.listen(_SERVIDOR_LOCAL):
            QLocalServer.removeServer(_SERVIDOR_LOCAL)
            servidor.listen(_SERVIDOR_LOCAL)
        self._servidor_local = servidor

    def _al_recibir_instancia(self) -> None:
        servidor = self._servidor_local
        if servidor is None or not servidor.hasPendingConnections():
            return
        socket = servidor.nextPendingConnection()
        socket.readyRead.connect(lambda: self._al_leer_instancia(socket))
        socket.disconnected.connect(socket.deleteLater)

    def _al_leer_instancia(self, socket: QLocalSocket) -> None:
        accion = bytes(socket.readAll()).decode("utf-8", "replace").strip()
        if accion:
            self._accion_pendiente = accion
        self._aplicar_accion_pendiente()

    def _aplicar_accion_pendiente(self) -> None:
        accion = self._accion_pendiente
        self._accion_pendiente = None
        ventana = getattr(self, "_ventana_principal", None)
        if accion is None or ventana is None:
            return
        if ventana.isMinimized():
            ventana.showNormal()
        ventana.raise_()
        ventana.activateWindow()
        if accion == "alertas":
            ventana.abrir_alertas()

    def _configurar_comercio(self) -> bool:
        if not self._gestor_comercio.necesita_configuracion():
            return True
        configuracion = VentanaConfiguracion(self._gestor_comercio)
        return configuracion.exec() == QDialog.DialogCode.Accepted

    def ejecutar(self) -> int:
        if not self._configurar_comercio():
            return 0

        sesion = self._iniciar_sesion()
        if sesion is None:
            return 0
        self._abrir_principal(*sesion)
        self._aplicar_accion_pendiente()
        return self._qt.exec()

    def _iniciar_sesion(self) -> tuple[str, str] | None:
        sesion = self._primer_usuario()
        if sesion is None:
            login = VentanaLogin(self._autenticacion)
            if login.exec() != QDialog.DialogCode.Accepted:
                return None
            usuario = self._autenticacion.usuario_actual
            if usuario is None:
                # Aceptado sin sesion valida: no abrir la principal con
                # usuario vacio (quedaria operativa sin identidad).
                return None
            sesion = (usuario.nombre, usuario.permiso)
        return sesion

    def _primer_usuario(self) -> tuple[str, str] | None:
        if self._autenticacion.hay_usuarios():
            return None
        primer = VentanaPrimerUsuario(self._autenticacion)
        if primer.exec() != QDialog.DialogCode.Accepted:
            return None
        usuario = self._autenticacion.usuario_actual
        return (usuario.nombre, usuario.permiso) if usuario is not None else None

    def _abrir_principal(self, usuario: str, permiso: str = "") -> None:
        self._ventana_principal = VentanaPrincipal(
            self._gestor_stock, self._gestor_comercio, self._estadisticas,
            self._cierre, usuario, self._fiado,
            gestor_ventas=self._gestor_ventas, anulaciones=self._anulaciones,
            permiso=permiso, autenticacion=self._autenticacion,
            turnos=self._turnos, caja=self._caja)
        self._ventana_principal.sesion_cerrada.connect(self._cerrar_sesion)
        self._mostrar_ventana_principal()

    def _mostrar_ventana_principal(self) -> None:
        """Muestra la ventana principal; en modo táctil siempre maximizada.

        Maximizada no hay sombra DWM, por eso en modo normal se centra.
        """
        ventana = self._ventana_principal
        pantalla = QApplication.primaryScreen()
        disponible = pantalla.availableGeometry() if pantalla else None
        tactil = escala() > ESCALA_NORMAL

        if tactil:
            ventana.showMaximized()
            return

        if disponible is not None:
            ancho = min(1440, max(980, round(disponible.width() * 0.92)))
            alto = min(900, max(650, round(disponible.height() * 0.92)))
            ventana.resize(ancho, alto)
            ventana.move(
                disponible.x() + (disponible.width() - ancho) // 2,
                disponible.y() + (disponible.height() - alto) // 2,
            )
        ventana.show()

    def _cerrar_sesion(self) -> None:
        ventana = self._ventana_principal
        self._ventana_principal = None
        if ventana is not None:
            ventana.hide()
        self._autenticacion.cerrar_sesion()
        sesion = self._iniciar_sesion()
        if ventana is not None:
            ventana.permitir_cierre()
            ventana.close()
            ventana.deleteLater()
        if sesion is None:
            self._qt.quit()
            return
        self._abrir_principal(*sesion)


if __name__ == "__main__":
    sys.exit(Aplicacion(sys.argv).ejecutar())
