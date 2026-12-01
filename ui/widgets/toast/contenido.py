from __future__ import annotations

from collections.abc import Sequence

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ui.estilos import escala as escala_activa
from ui.tema import color_tema, familia
from ui.widgets.toast.cola import Fila

class ContenidoAviso(QWidget):

    def __init__(
        self,
        intro: str = "",
        filas: Sequence[Fila] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._intro_texto = intro
        self._filas = list(filas)
        self._acento = color_tema("texto_suave")
        self._color_intro: str | None = None
        self._color_texto: str | None = None
        self.setStyleSheet("background: transparent;")

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)

        self._intro = QLabel(intro, self)
        self._intro.setWordWrap(True)
        self._layout.addWidget(self._intro)

        self._contenedor = QWidget(self)
        self._contenedor.setStyleSheet("background: transparent;")
        self._layout_filas = QVBoxLayout(self._contenedor)
        self._layout_filas.setContentsMargins(0, 0, 0, 0)
        self._layout_filas.setSpacing(4)
        self._layout.addWidget(self._contenedor)

        self._renderizar()

    def actualizar(self, intro: str | None = None, filas: Sequence[Fila] | None = None) -> None:
        if intro is not None:
            self._intro_texto = intro
        if filas is not None:
            self._filas = list(filas)
        self._renderizar()

    def set_acento(self, acento: str) -> None:
        if acento == self._acento:
            return
        self._acento = acento
        self._renderizar()

    def actualizar_tema(
        self,
        acento: str | None = None,
        *,
        color_texto: str | None = None,
        color_intro: str | None = None,
    ) -> None:
        self._acento = acento or color_tema("texto_suave")
        self._color_texto = color_texto
        self._color_intro = color_intro
        self._renderizar()

    def _limpiar(self) -> None:
        while self._layout_filas.count():
            item = self._layout_filas.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            sublayout = item.layout()
            if sublayout is not None:
                while sublayout.count():
                    subitem = sublayout.takeAt(0)
                    if subitem.widget() is not None:
                        subitem.widget().deleteLater()

    def _renderizar(self) -> None:
        esc = min(escala_activa(), 1.4)
        tam = round(10 * esc)
        tam_badge = round(9 * esc)
        pad_v = round(1.5 * esc)
        pad_h = round(6 * esc)
        radio = round(5 * esc)
        fuente = f"font-family: 'Segoe UI', '{familia()}';"
        color_intro = self._color_intro or color_tema("texto_secundario")
        color_nombre = self._color_texto or color_tema("texto_fuerte")

        self._intro.setText(self._intro_texto)
        self._intro.setVisible(bool(self._intro_texto))
        self._intro.setStyleSheet(
            f"color: {color_intro}; font-size: {tam}pt; {fuente}"
        )

        self._limpiar()
        for fila in self._filas:
            renglon = QHBoxLayout()
            renglon.setContentsMargins(0, 0, 0, 0)
            renglon.setSpacing(round(6 * esc))

            punto = QLabel("•", self._contenedor)
            punto.setStyleSheet(f"color: {self._acento}; font-size: {tam}pt; {fuente}")
            renglon.addWidget(punto, 0, Qt.AlignmentFlag.AlignTop)

            nombre = QLabel(fila.nombre, self._contenedor)
            nombre.setToolTip(fila.nombre)
            nombre.setWordWrap(True)
            nombre.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            nombre.setStyleSheet(
                f"color: {color_nombre}; font-size: {tam}pt; {fuente}"
            )
            renglon.addWidget(nombre, 1)

            if fila.badge:
                badge = QLabel(fila.badge, self._contenedor)
                badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                if fila.critico:
                    fondo = color_tema("pastilla_negativa")
                    frente = color_tema("rojo_texto")
                    borde = color_tema("borde_negativo")
                else:
                    fondo = color_tema("fondo_insignia")
                    frente = color_tema("texto_secundario")
                    borde = color_tema("borde_suave")
                badge.setStyleSheet(
                    f"background-color: {fondo}; color: {frente};"
                    f" border: 1px solid {borde}; border-radius: {radio}px;"
                    f" padding: {pad_v}px {pad_h}px; font-size: {tam_badge}pt;"
                    f" font-weight: 500; {fuente}"
                )
                renglon.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)

            self._layout_filas.addLayout(renglon)

        self._contenedor.setVisible(bool(self._filas))
        self.adjustSize()

__all__ = ["ContenidoAviso"]
