from __future__ import annotations

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    PrimaryPushButton,
    PushButton,
    SimpleCardWidget,
    TableWidget,
)

from models.usuario import Usuario
from services.caja import ServicioCaja
from services.turnos import ErrorTurno, ServicioTurnos
from ui.fluent import CLARO, OSCURO
from utils.formato import diferencia as diferencia_montos
from utils.formato import formatear_dinero
from views.dialogo_turno import DialogoAbrirTurno, DialogoCerrarTurno
from views.ventana_base import VentanaBase


def _tinta(nombre: str) -> tuple[QColor, QColor]:
    """Devuelve el par (claro, oscuro) de un token Fluent para labels adaptativos."""
    return QColor(CLARO[nombre]), QColor(OSCURO[nombre])


class SeccionTurnos(SimpleCardWidget, VentanaBase):
    """Tarjeta con el estado del turno de caja y las acciones para abrirlo o cerrarlo."""

    def __init__(self, servicio: ServicioTurnos, usuario: str, permiso: str,
                 parent: QWidget | None = None,
                 caja: ServicioCaja | None = None) -> None:
        super().__init__(parent)
        self._servicio = servicio
        self._caja = caja if caja is not None else getattr(servicio, "caja", None)
        self._usuario = usuario
        self._permiso = permiso
        self._admin = Usuario.es_admin(permiso)
        self._ventana = parent
        self.setObjectName("grpTurnos")
        self.setBorderRadius(8)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        fila_superior = QHBoxLayout()
        fila_superior.setContentsMargins(0, 0, 0, 0)
        fila_superior.setSpacing(8)

        self.lblEstado = BodyLabel("", self)
        self.lblEstado.setWordWrap(True)
        fila_superior.addWidget(self.lblEstado, 1)

        self.btnAbrir = PushButton("Abrir turno", self)
        self.btnAbrir.setObjectName("btnAbrirTurno")
        self.btnAbrir.clicked.connect(self.abrir)
        fila_superior.addWidget(self.btnAbrir)

        self.btnCerrar = PrimaryPushButton("Cerrar turno", self)
        self.btnCerrar.setObjectName("btnCerrarTurno")
        self.btnCerrar.clicked.connect(self.cerrar)
        fila_superior.addWidget(self.btnCerrar)

        layout.addLayout(fila_superior)

        self.tabla = TableWidget(self)
        self.tabla.setObjectName("tblTurnos")
        self.tabla.setColumnCount(7)
        self.tabla.setHorizontalHeaderLabels([
            "Turno", "Apertura", "Cierre", "Fondo", "Esperado",
            "Declarado", "Diferencia",
        ])
        self.tabla.setVisible(False)

        self.actualizar()

    @property
    def caja(self) -> ServicioCaja | None:
        return self._caja

    @caja.setter
    def caja(self, valor: ServicioCaja | None) -> None:
        self._caja = valor

    def actualizar(self, dia_cerrado: bool = False) -> bool:
        if self._caja is None:
            self._caja = getattr(self._servicio, "caja", None)
        try:
            turno = self._servicio.abierto()
            arqueo = self._servicio.arqueo(turno) if turno is not None else None
        except ErrorTurno as error:
            self.lblEstado.setText(str(error))
            self.btnAbrir.setEnabled(False)
            self.btnCerrar.setEnabled(False)
            self.tabla.setRowCount(0)
            return False
        if dia_cerrado and turno is None:
            self.lblEstado.setText("Día cerrado: operaciones de turno deshabilitadas.")
            self.lblEstado.setTextColor(*_tinta("gris_medio"))
            self.btnAbrir.setEnabled(False)
            self.btnCerrar.setEnabled(False)
            self.btnCerrar.setToolTip("")
        elif turno is None:
            self.lblEstado.setText(
                "Sin turno abierto. Abrí un turno para rendir el efectivo al terminar.")
            self.lblEstado.setTextColor(*_tinta("gris_medio"))
            self.btnAbrir.setEnabled(True)
            self.btnCerrar.setEnabled(False)
            self.btnCerrar.setToolTip("")
        else:
            self.lblEstado.setText(
                f"Turno #{turno.id_turno} Abierto · Fondo {formatear_dinero(turno.fondo_inicial)} · "
                f"Esperado {formatear_dinero(arqueo.efectivo_esperado)}"
            )
            self.lblEstado.setTextColor(*_tinta("texto"))
            self.btnAbrir.setEnabled(False)
            puede_cerrar = self._puede_cerrar(turno)
            self.btnCerrar.setEnabled(puede_cerrar)
            self.btnCerrar.setToolTip(
                "" if puede_cerrar
                else "Solo quien abrió el turno o un administrador puede cerrarlo.")

        self._cargar_historial(arqueo)
        return turno is not None

    def _puede_cerrar(self, turno) -> bool:
        return (self._admin or not turno.usuario_apertura
                or turno.usuario_apertura.casefold() == self._usuario.casefold())

    def _cargar_historial(self, arqueo_abierto) -> None:
        filas: list[list[str]] = []
        for turno in self._servicio.historial():
            cierre = (f"{turno.cierre_texto} · {turno.usuario_cierre}"
                      if turno.cerrado else "Abierto")
            if turno.abierto and arqueo_abierto is not None:
                esperado = formatear_dinero(arqueo_abierto.efectivo_esperado)
                declarado = "—"
                diferencia = "—"
            else:
                esperado = formatear_dinero(turno.efectivo_esperado)
                declarado = formatear_dinero(turno.declarado)
                diferencia = formatear_dinero(turno.diferencia)
            filas.append([
                f"#{turno.id_turno}",
                f"{turno.apertura_texto} · {turno.usuario_apertura}",
                cierre,
                formatear_dinero(turno.fondo_inicial),
                esperado,
                declarado,
                diferencia,
            ])
        self.llenar_tabla(self.tabla, filas)

    def _ventana_principal(self) -> QWidget | None:
        """Devuelve la ventana que hospeda la sección, si corresponde."""
        if self._ventana is not None:
            return self._ventana
        return self.parent()

    def abrir(self) -> None:
        dialogo = DialogoAbrirTurno(self._servicio.sugerir_fondo(), self)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return
        fondo, notas = dialogo.datos
        try:
            self._servicio.abrir(fondo, self._usuario, notas)
        except ErrorTurno as error:
            self.mostrar_advertencia("Turno de caja", str(error))
            self.actualizar()
            return
        self.actualizar()
        padre = self._ventana_principal()
        if padre is not None and hasattr(padre, "recalcular"):
            padre.recalcular()

    def cerrar(self) -> None:
        try:
            turno = self._servicio.abierto()
        except ErrorTurno:
            self.actualizar()
            return
        if turno is None:
            self.mostrar_advertencia(
                "Turno de caja", "No hay un turno abierto para cerrar.")
            self.actualizar()
            return
        if not self._puede_cerrar(turno):
            self.mostrar_advertencia(
                "Turno de caja",
                "Solo quien abrió el turno o un administrador puede cerrarlo.")
            return
        try:
            arqueo = self._servicio.arqueo(turno)
        except ErrorTurno as error:
            self.mostrar_advertencia("Turno de caja", str(error))
            return
        dialogo = DialogoCerrarTurno(
            arqueo.efectivo_esperado, turno.fondo_inicial,
            arqueo.efectivo_ventas, self,
            egresos=arqueo.egresos, ingresos=arqueo.ingresos,
            devoluciones_total=arqueo.devoluciones_total)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return
        declarado, notas = dialogo.datos
        diferencia = float(diferencia_montos(
            declarado, arqueo.efectivo_esperado))
        if abs(diferencia) >= 0.01 and not self.confirmar(
                "Cerrar con diferencia",
                f"Esperado: {formatear_dinero(arqueo.efectivo_esperado)}\n"
                f"Declarado: {formatear_dinero(declarado)}\n"
                f"Diferencia: {formatear_dinero(diferencia)}\n\n"
                "¿Cerrar el turno igual?"):
            return
        try:
            self._servicio.cerrar(
                declarado, self._usuario, self._permiso, notas)
        except ErrorTurno as error:
            self.mostrar_advertencia("Turno de caja", str(error))
            self.actualizar()
            return
        self.actualizar()
        padre = self._ventana_principal()
        if padre is not None and hasattr(padre, "recalcular"):
            padre.recalcular()
