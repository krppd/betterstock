from __future__ import annotations

import math
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontMetrics, QIcon
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
)
from qfluentwidgets import (
    BodyLabel,
    ComboBox,
    DoubleSpinBox,
    FluentIconBase,
    LineEdit,
    PushButton,
)

from models import medio_pago
from models.medio_pago import METODO_EFECTIVO, METODO_FIADO, METODO_MP, METODO_TRANSFERENCIA
from models.venta import Venta
from models.venta_registrada import PagoVenta
from services.excepciones import ErrorValidacion
from services.gestor_fiado import GestorFiado
from services.medios_edicion import MEDIOS_PARA_ELEGIR
from ui.estilos import ROJO_TEXTO, VERDE_TEXTO, TAMANO_BODY, TAMANO_DISPLAY, TAMANO_MICRO, fuente
from ui.tema import color as color_tema
from ui.widgets.etiqueta_rodante import EtiquetaRodante
from utils.formato import diferencia as diferencia_montos
from utils.formato import formatear_dinero
from views.ventana_base import VentanaBase

COLOR_DETALLE = color_tema("gris_detalle")
MAXIMO_MONTO = 1_000_000_000_000.0

MEDIOS_DE_LA_EDICION = MEDIOS_PARA_ELEGIR


class _FluentComboBox(ComboBox):
    def addItem(self, text: str, icon_or_data: Any = None, userData: Any = None) -> None:
        if userData is None and icon_or_data is not None:
            if not isinstance(icon_or_data, (QIcon, FluentIconBase)):
                super().addItem(text, userData=icon_or_data)
                return
        super().addItem(text, icon=icon_or_data, userData=userData)


class _UiCompat:
    def __init__(self, owner) -> None:
        for attr in (
            "verticalLayout", "lblTotalPagar", "lblTotalCobrar", "lblDetalle", "linea",
            "lblMetodo", "cmbMetodo", "lblCliente", "cmbCliente", "lblSaldo", "lblMonto",
            "spnMonto", "lblVuelto", "lblDatos", "txtDatos", "hlyPagos",
            "hlyBotones", "btnCancelar", "btnCobrar",
        ):
            setattr(self, attr, getattr(owner, attr))


class VentanaCobro(QDialog, VentanaBase):
    def __init__(self, venta: Venta, fiado: GestorFiado | None = None, parent=None) -> None:
        super().__init__(parent)
        self._venta = venta
        self._total = round(venta.total, 2)
        self._fiado = fiado
        self._iniciar_interfaz()
        for etiqueta, codigo in MEDIOS_DE_LA_EDICION:
            self.ui.cmbMetodo.addItem(etiqueta, codigo)
        self._cargar_clientes()
        self._ampliar_spinbox(self.total_cobrar)
        self.ui.spnMonto.setValue(self.total_cobrar)
        self.ui.cmbMetodo.currentIndexChanged.connect(self._elegir_metodo)
        self.ui.cmbCliente.currentIndexChanged.connect(self.actualizar)
        self.ui.spnMonto.valueChanged.connect(self.actualizar)
        self.ui.btnCobrar.clicked.connect(self.aceptar)
        self.ui.btnCancelar.clicked.connect(self.reject)
        self.ui.btnCobrar.setDefault(True)
        self.ui.btnCancelar.setAutoDefault(False)
        self.actualizar()

    def _iniciar_interfaz(self) -> None:
        self.setObjectName("Form")
        self.setWindowTitle("Cobrar")
        self.setFixedSize(380, 600)

        layout = QVBoxLayout(self)
        layout.setObjectName("verticalLayout")
        layout.setContentsMargins(20, 24, 20, 20)
        layout.setSpacing(10)

        self.lblTotalPagar = BodyLabel("TOTAL A COBRAR:", self)
        self.lblTotalPagar.setFont(fuente(TAMANO_BODY, negrita=True))
        self.lblTotalPagar.setObjectName("lblTotalPagar")
        layout.addWidget(self.lblTotalPagar)

        self.lblTotalCobrar = EtiquetaRodante(parent=self, alineacion=Qt.AlignmentFlag.AlignCenter)
        font_cobrar = fuente(TAMANO_DISPLAY, negrita=True, tabular=True)
        self.lblTotalCobrar.setFont(font_cobrar)
        self.lblTotalCobrar.setStyleSheet(f"color: {VERDE_TEXTO};")
        self.lblTotalCobrar.setObjectName("lblTotalCobrar")
        self.lblTotalCobrar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lblTotalCobrar)

        self.lblDetalle = BodyLabel("", self)
        font_detalle = fuente(TAMANO_MICRO)
        self.lblDetalle.setFont(font_detalle)
        self.lblDetalle.setObjectName("lblDetalle")
        self.lblDetalle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lblDetalle.setWordWrap(True)
        self.lblDetalle.setVisible(False)
        layout.addWidget(self.lblDetalle)

        self.linea = QFrame(self)
        self.linea.setObjectName("linea")
        self.linea.setFrameShape(QFrame.Shape.HLine)
        self.linea.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(self.linea)

        self.lblMetodo = BodyLabel("Medio de pago:", self)
        self.lblMetodo.setObjectName("lblMetodo")
        layout.addWidget(self.lblMetodo)

        self.cmbMetodo = _FluentComboBox(self)
        self.cmbMetodo.setObjectName("cmbMetodo")
        self.cmbMetodo.setMinimumHeight(30)
        layout.addWidget(self.cmbMetodo)

        self.lblCliente = BodyLabel("Cliente:", self)
        self.lblCliente.setObjectName("lblCliente")
        layout.addWidget(self.lblCliente)

        self.cmbCliente = _FluentComboBox(self)
        self.cmbCliente.setObjectName("cmbCliente")
        self.cmbCliente.setMinimumHeight(30)
        layout.addWidget(self.cmbCliente)

        self.lblSaldo = BodyLabel("", self)
        self.lblSaldo.setObjectName("lblSaldo")
        layout.addWidget(self.lblSaldo)

        self.lblMonto = BodyLabel("Monto recibido:", self)
        self.lblMonto.setObjectName("lblMonto")
        layout.addWidget(self.lblMonto)

        self.spnMonto = DoubleSpinBox(self)
        self.spnMonto.setObjectName("spnMonto")
        self.spnMonto.setDecimals(2)
        self.spnMonto.setMinimum(0.0)
        self.spnMonto.setMaximum(MAXIMO_MONTO)
        self.spnMonto.setMinimumHeight(30)
        layout.addWidget(self.spnMonto)

        self.lblVuelto = EtiquetaRodante(parent=self, alineacion=Qt.AlignmentFlag.AlignCenter)
        font_vuelto = fuente(TAMANO_BODY, negrita=True, tabular=True)
        self.lblVuelto.setFont(font_vuelto)
        self.lblVuelto.setObjectName("lblVuelto")
        self.lblVuelto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lblVuelto)

        self.lblDatos = BodyLabel("", self)
        self.lblDatos.setObjectName("lblDatos")
        layout.addWidget(self.lblDatos)

        self.txtDatos = LineEdit(self)
        self.txtDatos.setObjectName("txtDatos")
        self.txtDatos.setMaxLength(60)
        self.txtDatos.setMinimumHeight(30)
        layout.addWidget(self.txtDatos)

        self.hlyPagos = QHBoxLayout()
        self.hlyPagos.setObjectName("hlyPagos")
        layout.addLayout(self.hlyPagos)

        spacer = QSpacerItem(20, 10, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
        layout.addItem(spacer)

        self.hlyBotones = QHBoxLayout()
        self.hlyBotones.setObjectName("hlyBotones")
        self.btnCancelar = PushButton("Cancelar", self)
        self.btnCancelar.setObjectName("btnCancelar")
        self.btnCancelar.setMinimumHeight(36)
        self.hlyBotones.addWidget(self.btnCancelar)
        self.btnCobrar = PushButton("Cobrar", self)
        font_cobrar_btn = fuente(TAMANO_BODY, negrita=True)
        self.btnCobrar.setFont(font_cobrar_btn)
        self.btnCobrar.setObjectName("btnCobrar")
        self.btnCobrar.setMinimumHeight(36)
        self.hlyBotones.addWidget(self.btnCobrar)
        layout.addLayout(self.hlyBotones)

        self.verticalLayout = layout
        self.ui = _UiCompat(self)

    @property
    def metodo(self) -> str:
        return self.ui.cmbMetodo.currentData()

    @property
    def monto(self) -> float:
        return self.ui.spnMonto.value()

    @property
    def datos(self) -> str:
        return self.ui.txtDatos.text().strip()

    @property
    def cliente(self) -> str:
        if self.metodo != METODO_FIADO:
            return ""
        codigo = self.ui.cmbCliente.currentData()
        return str(codigo or "").strip()

    @property
    def total_cobrar(self) -> float:
        return self._total

    @property
    def pagos(self) -> tuple[PagoVenta, ...]:
        return ()

    @property
    def cliente_fiado(self) -> str:
        return self.cliente if self.metodo == METODO_FIADO else ""

    @property
    def vuelto(self) -> float:
        return float(diferencia_montos(self.monto, self.total_cobrar))

    @property
    def faltante(self) -> float:
        return max(0.0, float(diferencia_montos(self.total_cobrar, self.monto)))

    @property
    def resultado(self) -> tuple[str, float, str, str]:
        return self.metodo, self.monto, self.datos, self.cliente

    def _ampliar_spinbox(self, monto: float) -> None:
        if not math.isfinite(monto):
            return
        self.ui.spnMonto.setMaximum(
            max(self.ui.spnMonto.maximum(), math.ceil(monto)))

    def _cargar_clientes(self) -> None:
        self.ui.cmbCliente.clear()
        if self._fiado is None:
            return
        for cliente in self._fiado.listar_clientes():
            deuda = self._fiado.saldo(cliente.identificador)
            texto = f"{cliente.nombre} — debe {formatear_dinero(deuda)}"
            if cliente.limite > 0:
                texto += f" (tope {formatear_dinero(cliente.limite)})"
            self.ui.cmbCliente.addItem(texto, cliente.identificador)

    def _mostrar_detalle(self) -> None:
        partes = []
        if self._venta.recargo:
            partes.append(f"Recargo {self._venta.recargo:g} %")
        if self._venta.descuento_global:
            partes.append(f"Descuento {self._venta.descuento_global:g} %")
        if not partes:
            self.ui.lblDetalle.setText("")
            self.ui.lblDetalle.setVisible(False)
            return
        self.ui.lblDetalle.setText(" · ".join(partes))
        self.ui.lblDetalle.setStyleSheet(f"color: {COLOR_DETALLE};")
        self.ui.lblDetalle.setVisible(True)

    def _mostrar_total(self) -> None:
        etiqueta = self.ui.lblTotalCobrar
        texto = formatear_dinero(self.total_cobrar)
        metricas = QFontMetrics(etiqueta.font())
        ancho_texto = max(metricas.horizontalAdvance(texto), metricas.boundingRect(texto).width())
        margenes = self.ui.verticalLayout.contentsMargins()
        ancho_necesario = ancho_texto + margenes.left() + margenes.right() + 12
        if ancho_necesario > self.width():
            self.setFixedWidth(ancho_necesario)
        etiqueta.mostrar(texto)

    def actualizar(self) -> None:
        es_fiado = self.metodo == METODO_FIADO
        efectivo = self.metodo == METODO_EFECTIVO
        self._mostrar_detalle()
        if not efectivo:
            self._ampliar_spinbox(self.total_cobrar)
            self.ui.spnMonto.setValue(self.total_cobrar)
        self.ui.spnMonto.setEnabled(efectivo)
        self.ui.lblCliente.setVisible(es_fiado)
        self.ui.cmbCliente.setVisible(es_fiado)
        self.ui.lblSaldo.setVisible(es_fiado)
        if es_fiado:
            self._mostrar_saldo()

        self._mostrar_total()

        vuelto = self.vuelto
        if vuelto < 0:
            self.ui.lblVuelto.mostrar(f"Falta: {formatear_dinero(-vuelto)}")
            self.ui.lblVuelto.setStyleSheet(f"color: {ROJO_TEXTO};")
        else:
            self.ui.lblVuelto.mostrar(f"Vuelto: {formatear_dinero(vuelto)}")
            self.ui.lblVuelto.setStyleSheet(f"color: {VERDE_TEXTO};")

        texto, pedir = medio_pago.pedir_datos(self.metodo)
        self.ui.lblDatos.setText(texto)
        self.ui.lblDatos.setVisible(pedir)
        self.ui.txtDatos.setVisible(pedir)
        if not pedir:
            self.ui.txtDatos.clear()

    def _elegir_metodo(self) -> None:
        self.actualizar()

    def _confirmar_medios(self, medio: str, importe: float) -> bool:
        if medio == METODO_TRANSFERENCIA:
            return self.confirmar(
                "Transferencia",
                f"¿Impactó la transferencia de {formatear_dinero(importe)}?\n\n"
                "Verificala en el homebanking antes de aceptar.")
        if medio == METODO_MP:
            return self.confirmar(
                "Mercado Pago",
                f"¿Registrás el cobro de {formatear_dinero(importe)} por Mercado Pago "
                "de forma manual?\n\n"
                "La edición libre no conecta con la API: anotá el comprobante si querés.")
        return True

    def _validar_fiado(self, importe: float) -> bool:
        if self._fiado is None or not self.cliente:
            self.mostrar_advertencia("Fiado", "Elegí el cliente para la venta fiada.")
            return False
        try:
            self._fiado.validar_cargo(self.cliente, importe)
        except ErrorValidacion as error:
            self.mostrar_advertencia("Fiado", str(error))
            return False
        return True

    def _mostrar_saldo(self) -> None:
        if self._fiado is None or not self.cliente:
            self.ui.lblSaldo.setText("No hay clientes cargados.")
            return
        deuda = self._fiado.saldo(self.cliente)
        self.ui.lblSaldo.setText(f"Deuda actual: {formatear_dinero(deuda)}")

    def aceptar(self) -> None:
        metodo = self.metodo
        if metodo == METODO_EFECTIVO:
            if self.monto < self.total_cobrar:
                self.mostrar_advertencia(
                    "Cobro",
                    f"El monto recibido ({formatear_dinero(self.monto)}) es menor que el total "
                    f"a cobrar ({formatear_dinero(self.total_cobrar)}).\n\n"
                    f"Faltan {formatear_dinero(self.faltante)}.\n\n"
                    "La venta no se cobró: corregí el monto recibido y volvé a cobrar.")
                return
        elif metodo == METODO_FIADO:
            if not self._validar_fiado(self.total_cobrar):
                return
        elif not self._confirmar_medios(metodo, self.total_cobrar):
            return
        self.accept()
