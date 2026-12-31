from __future__ import annotations

from PyQt6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    CardWidget,
    FluentIcon as FIF,
    PushButton,
    SearchLineEdit,
    TableWidget,
)

from services.gestor_clientes import GestorClientes
from views.formulario_cliente import FormularioCliente
from views.ventana_base import VentanaBase


class _UiClientes:
    """Namespace con los widgets Fluent de la vista (``self.ui.*``)."""


class VentanaClientes(QWidget, VentanaBase):

    def __init__(self, clientes: GestorClientes) -> None:
        super().__init__()
        self._clientes = clientes
        self._codigos: list[str] = []
        self.ui = _UiClientes()
        self._iniciar_interfaz()
        self.ui.txtBuscar.textChanged.connect(lambda _texto: self.cargar())
        self.ui.btnNuevo.clicked.connect(self.nuevo_cliente)
        self.ui.btnEditar.clicked.connect(self.editar_cliente)
        self.cargar()

    def _iniciar_interfaz(self) -> None:
        self.setWindowTitle("Clientes")
        self.setMinimumSize(640, 480)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 12)
        layout.setSpacing(12)

        barra = QHBoxLayout()
        barra.setSpacing(8)
        self.ui.txtBuscar = SearchLineEdit(self)
        self.ui.txtBuscar.setObjectName("txtBuscar")
        self.ui.txtBuscar.setAccessibleName("Buscar clientes")
        self.ui.txtBuscar.setPlaceholderText("Nombre o código...")
        self.ui.txtBuscar.setClearButtonEnabled(True)
        self.ui.txtBuscar.setMinimumWidth(220)
        barra.addWidget(self.ui.txtBuscar, 1)
        layout.addLayout(barra)

        tarjeta = CardWidget(self)
        lay_tarjeta = QVBoxLayout(tarjeta)
        lay_tarjeta.setContentsMargins(16, 12, 16, 12)
        lay_tarjeta.setSpacing(8)

        self.ui.tblClientes = TableWidget(tarjeta)
        self.ui.tblClientes.setObjectName("tblClientes")
        self.ui.tblClientes.setAccessibleName("Listado de clientes")
        self.ui.tblClientes.setColumnCount(3)
        self.ui.tblClientes.setHorizontalHeaderLabels(["Código", "Nombre", "Teléfono"])
        self.ui.tblClientes.setBorderVisible(True)
        self.ui.tblClientes.setBorderRadius(8)
        lay_tarjeta.addWidget(self.ui.tblClientes, 1)

        self.ui.btnNuevo = PushButton(FIF.ADD, "Nuevo cliente", tarjeta)
        self.ui.btnNuevo.setObjectName("btnNuevo")
        self.ui.btnEditar = PushButton(FIF.EDIT, "Editar", tarjeta)
        self.ui.btnEditar.setObjectName("btnEditar")

        botones = QHBoxLayout()
        botones.setSpacing(8)
        for boton in (self.ui.btnNuevo, self.ui.btnEditar):
            botones.addWidget(boton)
        botones.addStretch(1)
        lay_tarjeta.addLayout(botones)
        layout.addWidget(tarjeta, 3)

        self.estirar_columnas(self.ui.tblClientes, columnas_compactas=(0,))

    def al_mostrar(self) -> None:
        self.cargar()

    def cargar(self) -> None:
        clientes = self._clientes.buscar_clientes(self.ui.txtBuscar.text())
        self._codigos = [c.identificador for c in clientes]
        self.llenar_tabla(self.ui.tblClientes, [
            [c.identificador, c.nombre, c.telefono] for c in clientes])

    def _codigo_seleccionado(self, mensaje: str) -> str | None:
        seleccion = self.ui.tblClientes.selectedItems()
        if not seleccion:
            self.mostrar_advertencia("Clientes", mensaje)
            return None
        fila = seleccion[0].row()
        if fila < 0 or fila >= len(self._codigos):
            return None
        return self._codigos[fila]

    def nuevo_cliente(self) -> None:
        if FormularioCliente(self._clientes, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.cargar()

    def editar_cliente(self) -> None:
        codigo = self._codigo_seleccionado("Elegí un cliente para editar.")
        if codigo is None:
            return
        cliente = self._clientes.buscar_cliente(codigo)
        if cliente is None:
            return
        if FormularioCliente(self._clientes, cliente, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.cargar()
