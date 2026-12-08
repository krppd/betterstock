from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from PyQt6.QtCore import pyqtBoundSignal
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QHeaderView, QMessageBox, QTableWidget, QTableWidgetItem, QWidget)

from services.preferencias import reducir_animaciones
from ui.estilos import TAMANO_SMALL, fuente
from ui.widgets.toast import Fila, HostAvisos
from ui.widgets.toast.cola import ICONO_AUTO

NUMERO = re.compile(r"^[^0-9]*-?[0-9][0-9.,]*\s*%?$")


def es_numerico(texto: str) -> bool:
    limpio = str(texto).strip()
    if not limpio:
        return False
    return bool(NUMERO.match(limpio))


class VentanaBase:
    def avisar(
        self,
        mensaje: str = "",
        *,
        titulo: str | None = None,
        tipo: str = "info",
        duracion: int | None = None,
        key: str | None = None,
        filas: Sequence[Fila] | None = None,
        intro: str = "",
        closable: bool | None = None,
        posicion: str | None = None,
        origen: QWidget | None = None,
        tint: dict[str, str] | None = None,
        icono: str | None | object = ICONO_AUTO,
        contenido: QWidget | None = None,
    ) -> int:
        return self._host_avisos().mostrar(
            mensaje,
            titulo=titulo,
            tipo=tipo,
            duracion=duracion,
            key=key,
            filas=filas,
            intro=intro,
            closable=closable,
            posicion=posicion,
            origen=origen,
            tint=tint,
            icono=icono,
            contenido=contenido,
        )

    def _host_avisos(self) -> HostAvisos:
        host = getattr(self, "_host_avisos_instancia", None)
        if host is None:
            host = HostAvisos(self._contenedor_avisos(), reduced_motion=reducir_animaciones())
            self._host_avisos_instancia = host
        return host

    @staticmethod
    def actualizar_movimiento_avisos(reducido: bool) -> None:
        for ventana in QApplication.topLevelWidgets():
            for host in ventana.findChildren(HostAvisos):
                host.reduced_motion = reducido

    def _contenedor_avisos(self) -> QWidget:
        return self._como_widget()

    def mostrar_advertencia(self, titulo: str, mensaje: str) -> None:
        QMessageBox.warning(self._como_widget(), titulo, mensaje)

    def mostrar_informacion(self, titulo: str, mensaje: str) -> None:
        QMessageBox.information(self._como_widget(), titulo, mensaje)

    def confirmar(self, titulo: str, pregunta: str) -> bool:
        respuesta = QMessageBox.question(
            self._como_widget(), titulo, pregunta,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        return respuesta == QMessageBox.StandardButton.Yes

    def elegir(self, titulo: str, mensaje: str, opciones: Sequence[tuple[str, str, str]]) -> str | None:
        roles = {
            "aceptar": QMessageBox.ButtonRole.AcceptRole,
            "rechazar": QMessageBox.ButtonRole.RejectRole,
            "destructivo": QMessageBox.ButtonRole.DestructiveRole,
            "ayuda": QMessageBox.ButtonRole.HelpRole,
        }

        dialogo = QMessageBox(self._como_widget())
        dialogo.setWindowTitle(titulo)
        dialogo.setText(mensaje)
        dialogo.setIcon(QMessageBox.Icon.Warning)
        claves_por_boton = {}
        cancelar = None
        for clave, etiqueta, rol in opciones:
            boton = dialogo.addButton(etiqueta, roles[rol])
            claves_por_boton[boton] = clave
            if rol == "rechazar" and cancelar is None:
                cancelar = clave
                dialogo.setEscapeButton(boton)

        dialogo.exec()
        return claves_por_boton.get(dialogo.clickedButton(), cancelar)

    @staticmethod
    def reconectar(senal: pyqtBoundSignal, receptor: Callable[[], None]) -> None:
        try:
            senal.disconnect()
        except TypeError:
            pass
        senal.connect(receptor)

    @staticmethod
    def estirar_columnas(tabla: QTableWidget, columnas_compactas: Sequence[int] = ()) -> None:
        """Reparte el ancho sobrante entre columnas que no se ajustan a su contenido."""
        tabla.setAlternatingRowColors(True)
        encabezado = tabla.horizontalHeader()
        encabezado.setStretchLastSection(False)
        encabezado.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for columna in columnas_compactas:
            encabezado.setSectionResizeMode(columna, QHeaderView.ResizeMode.ResizeToContents)

    @staticmethod
    def llenar_tabla(
        tabla: QTableWidget, filas: Sequence[Sequence[str]], colores: Sequence[str | None] | None = None
    ) -> None:
        fuente_normal = fuente(TAMANO_SMALL)
        fuente_tabular = fuente(TAMANO_SMALL, tabular=True)
        tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tabla.setUpdatesEnabled(False)
        tabla.blockSignals(True)
        try:
            tabla.setRowCount(len(filas))
            for indice_fila, valores in enumerate(filas):
                color = colores[indice_fila] if colores else None
                for indice_columna, valor in enumerate(valores):
                    item = QTableWidgetItem(valor)
                    item.setFont(fuente_tabular if es_numerico(valor) else fuente_normal)
                    if color:
                        item.setForeground(QBrush(QColor(color)))
                    tabla.setItem(indice_fila, indice_columna, item)
        finally:
            tabla.blockSignals(False)
            tabla.setUpdatesEnabled(True)

    def _como_widget(self) -> QWidget:
        assert isinstance(self, QWidget), "VentanaBase debe combinarse con una clase de Qt"
        return self
