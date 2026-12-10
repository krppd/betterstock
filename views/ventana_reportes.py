from __future__ import annotations

from PyQt6 import QtCore
from PyQt6.QtWidgets import QWidget

from models.usuario import Usuario
from services.estadisticas_ventas import EstadisticasVentas
from services.gestor_stock import GestorStock
from ui.estilos import TAMANO_SMALL, fuente
from ui.generated.reportes_ui import Ui_Form as Ui_ReportesForm
from utils.formato import formatear_cantidad, formatear_dinero
from views.ventana_base import VentanaBase


class VentanaReportes(QWidget, VentanaBase):
    """Reportes de movimientos por rango de fechas."""

    def __init__(
        self, gestor_stock: GestorStock,
        estadisticas: EstadisticasVentas | None = None,
        permiso: str = Usuario.PERMISO_ADMIN,
    ) -> None:
        super().__init__()
        self._gestor_stock = gestor_stock
        self._estadisticas = estadisticas
        self._admin = Usuario.es_admin(permiso)
        self.ui = Ui_ReportesForm()
        self.ui.setupUi(self)
        self.estirar_columnas(self.ui.tableWidget)
        self.ui.tableWidget.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.ui.tableWidget.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setMinimumSize(565, 350)
        self.ui.dateDesde.setDate(QtCore.QDate.currentDate().addDays(-30))
        self.ui.dateHasta.setDate(QtCore.QDate.currentDate())
        self.ui.btnFiltrar.clicked.connect(self.filtrar_reportes)

        for campo in (self.ui.dateDesde, self.ui.dateHasta):
            campo.lineEdit().installEventFilter(self)
            campo.setToolTip("Hacé clic para elegir la fecha, o escribila yyyy/mm/dd")

        self.ui.lblTotal.setFont(fuente(TAMANO_SMALL, negrita=True, tabular=True))
        self.ui.horizontalLayout_2.setStretch(0, 1)
        self.ui.lblTotal.setVisible(self._admin)

        self.filtrar_reportes()

    def eventFilter(self, origen, evento) -> bool:
        if evento.type() == QtCore.QEvent.Type.MouseButtonPress:
            for campo in (self.ui.dateDesde, self.ui.dateHasta):
                if origen is campo.lineEdit():
                    self._abrir_calendario(campo)
                    return True
        return super().eventFilter(origen, evento)

    def _abrir_calendario(self, campo) -> None:
        # El calendario nativo del QDateEdit se ve mal con la hoja de la app
        # (días elidados a «...»); el CalendarView de Fluent es el que ya
        # usa Caja (SelectorFechaCaja) y se dimensiona con su sizeHint.
        try:
            from qfluentwidgets.components.date_time.calendar_view import CalendarView
        except Exception:
            calendario = campo.calendarWidget()
            if calendario is not None:
                calendario.setSelectedDate(campo.date())
                calendario.setMinimumSize(calendario.sizeHint())
                calendario.resize(calendario.sizeHint())
                origen = campo.mapToGlobal(QtCore.QPoint(0, campo.height()))
                calendario.move(origen)
                calendario.show()
            return
        vista = CalendarView(self.window())
        vista.setDate(campo.date())

        def _al_elegir(fecha, _vista=vista, _campo=campo) -> None:
            _campo.setDate(fecha)
            _vista.close()

        vista.dateChanged.connect(_al_elegir)
        x = int(campo.width() / 2 - vista.sizeHint().width() / 2)
        y = campo.height()
        vista.exec(campo.mapToGlobal(QtCore.QPoint(x, y)))

    def al_mostrar(self) -> None:
        self.filtrar_reportes()

    def filtrar_reportes(self) -> None:
        desde = self.ui.dateDesde.date().toPyDate()
        hasta = self.ui.dateHasta.date().toPyDate()
        if desde > hasta:
            # Sin aviso la tabla queda vacía sin explicar por qué.
            self.mostrar_advertencia(
                "Rango de fechas",
                "La fecha desde es posterior a la fecha hasta.\n\n"
                "Cambiá el rango para ver los movimientos.")
            return
        productos = self._gestor_stock.productos_por_codigo()
        movimientos = self._gestor_stock.filtrar_movimientos(
            desde=desde,
            hasta=hasta,
            tipo=self.ui.cmbTipo.currentText(),
        )

        filas = []
        for m in movimientos:
            producto = productos.get(m.codigo_producto)
            nombre = producto.nombre if producto else "Desconocido"
            precio = producto.precio_venta if producto else 0.0
            filas.append([m.fecha_texto, nombre, m.tipo, formatear_cantidad(m.cantidad),
                          formatear_dinero(precio)])
        self.llenar_tabla(self.ui.tableWidget, filas)

        total = self._gestor_stock.stock_valorizado()
        self.ui.lblTotal.setText(
            f"Stock total valorizado: {formatear_dinero(total)}" if self._admin else "")
