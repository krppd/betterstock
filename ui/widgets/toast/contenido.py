from __future__ import annotations

from collections.abc import Sequence

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ui.estilos import escala as escala_activa
from ui.tema import color_tema, familia
from ui.widgets.toast.cola import Fila

def escala_aviso() -> float:
    return min(escala_activa(), 1.5)


class _FilaAviso(QWidget):
    """Lay the badge below the name when both natural widths cannot fit."""

    def __init__(self, fila: Fila, espacio: int, estilos: tuple[str, str, str], parent: QWidget):
        super().__init__(parent)
        self.setObjectName("filaAviso")
        self._espacio = espacio
        self.punto = self._etiqueta("•", "puntoFila", estilos[0])
        self.nombre = self._etiqueta(fila.nombre, "nombreFila", estilos[1])
        self.badge = self._etiqueta(fila.badge, "badgeFila", estilos[2]) if fila.badge else None

    def _etiqueta(self, texto: str, objeto: str, estilo: str) -> QLabel:
        label = QLabel(texto, self)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setObjectName(objeto)
        label.setAccessibleName(texto)
        label.setToolTip(texto)
        label.setIndent(0)
        label.setStyleSheet(estilo)
        label.ensurePolished()
        return label

    @staticmethod
    def _ancho_label(label: QLabel) -> int:
        margen = label.contentsMargins()
        return (label.fontMetrics().horizontalAdvance(label.accessibleName()) + 2
                + margen.left() + margen.right())

    def ancho_natural(self) -> int:
        return sum(self._ancho_label(label) for label in (self.punto, self.nombre, self.badge)
                   if label is not None) + self._espacio * (2 if self.badge else 1)

    @classmethod
    def _colocar(cls, label: QLabel, x: int, y: int, disponible: int) -> None:
        ancho = min(disponible, cls._ancho_label(label))
        margen = label.contentsMargins()
        texto = label.accessibleName()
        if ancho < cls._ancho_label(label):
            texto = label.fontMetrics().elidedText(
                texto, Qt.TextElideMode.ElideRight, max(0, ancho - margen.left() - margen.right() - 2)
            )
        label.setText(texto)
        label.setGeometry(x, y, max(0, ancho), label.sizeHint().height())

    def distribuir(self, ancho: int) -> int:
        ap = self._ancho_label(self.punto)
        x = ap + self._espacio
        disponible = max(0, ancho - x)
        self._colocar(self.punto, 0, 0, ap)
        self._colocar(self.nombre, x, 0, disponible)
        alto = max(self.punto.height(), self.nombre.height())
        if self.badge is not None:
            debajo = self.ancho_natural() > ancho
            bx = x if debajo else self.nombre.geometry().right() + 1 + self._espacio
            by = alto + 2 if debajo else 0
            self._colocar(self.badge, bx, by, max(0, ancho - bx))
            alto = max(alto, by + self.badge.height())
        self.setFixedHeight(alto)
        return alto


class ContenidoAviso(QWidget):
    filas_actualizadas = pyqtSignal()

    def __init__(
        self,
        intro: str = "",
        filas: Sequence[Fila] = (),
        parent: QWidget | None = None,
        *,
        filas_omitidas: int = 0,
    ) -> None:
        super().__init__(parent)
        self._intro_texto = intro
        self._filas = list(filas)
        self._filas_omitidas = max(0, filas_omitidas)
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

        self._renglones: list[_FilaAviso] = []
        self._resumen = QLabel(self)
        self._resumen.setObjectName("resumenFilas")
        self._resumen.hide()
        self._layout.addWidget(self._resumen)
        self._renderizar()

    def actualizar(
        self, intro: str | None = None, filas: Sequence[Fila] | None = None, *,
        filas_omitidas: int | None = None,
    ) -> None:
        if intro is not None:
            self._intro_texto = intro
        if filas is not None:
            self._filas = list(filas)
        if filas_omitidas is not None:
            self._filas_omitidas = max(0, filas_omitidas)
        self._renderizar()
        self.filas_actualizadas.emit()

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
                widget.hide()
                widget.deleteLater()

    def _renderizar(self) -> None:
        esc = escala_aviso()
        tam = round(10 * esc)
        tam_badge = round(9 * esc)
        pad_v = round(1.5 * esc)
        pad_h = round(6 * esc)
        radio = round(5 * esc)
        fuente = f"font-family: '{familia()}';"
        color_intro = self._color_intro or color_tema("texto_secundario")
        color_nombre = self._color_texto or color_tema("texto_fuerte")

        self._intro.setText(self._intro_texto)
        self._intro.setVisible(bool(self._intro_texto))
        self._intro.setStyleSheet(
            f"color: {color_intro}; font-size: {tam}pt; {fuente}"
        )

        self._limpiar()
        self._renglones.clear()
        estilo_nombre = f"color: {color_nombre}; font-size: {tam}pt; {fuente}"
        self._resumen.setStyleSheet(estilo_nombre)
        self._resumen.hide()
        for fila in self._filas:
            if fila.critico:
                fondo = color_tema("rojo_texto")
                frente = color_tema("superficie")
                borde = fondo
            else:
                fondo = color_tema("fondo_insignia")
                frente = color_tema("texto_secundario")
                borde = color_tema("borde_suave")
            estilos = (
                f"color: {self._acento}; font-size: {tam}pt; {fuente}",
                estilo_nombre,
                f"background-color: {fondo}; color: {frente};"
                f" border: 1px solid {borde}; border-radius: {radio}px;"
                f" padding: {pad_v}px {pad_h}px; font-size: {tam_badge}pt;"
                f" font-weight: 500; {fuente}",
            )
            renglon = _FilaAviso(fila, round(6 * esc), estilos, self._contenedor)
            self._renglones.append(renglon)
            self._layout_filas.addWidget(renglon)
        self._contenedor.setVisible(bool(self._filas))
        self.updateGeometry()

    def ancho_filas(self) -> int:
        return max((r.ancho_natural() for r in self._renglones), default=0)

    def distribuir(self, ancho: int, alto_disponible: int) -> None:
        self.ensurePolished()
        alturas = [r.distribuir(ancho) for r in self._renglones]
        extras = [self._layout.itemAt(i).widget() for i in range(self._layout.count())]
        for widget in extras:
            if widget not in (self._contenedor, self._resumen) and not widget.isHidden():
                alto_disponible -= max(widget.heightForWidth(ancho), widget.sizeHint().height())
                alto_disponible -= self._layout.spacing()
        espacio = self._layout_filas.spacing()
        cantidad = len(alturas)
        if self._filas_omitidas or sum(alturas) + max(0, cantidad - 1) * espacio > alto_disponible:
            alto_disponible -= self._resumen.fontMetrics().height() + self._layout.spacing()
            cantidad = 0
            for alto in alturas:
                if alto > alto_disponible:
                    break
                cantidad += 1
                alto_disponible -= alto + espacio
        for i, fila in enumerate(self._renglones):
            fila.setVisible(i < cantidad)
        self._contenedor.setVisible(cantidad > 0)
        omitidas = self._filas_omitidas + len(alturas) - cantidad
        self._resumen.setText(f"+{omitidas} más")
        self._resumen.setVisible(omitidas > 0)
        self._contenedor.setFixedHeight(sum(alturas[:cantidad]) + max(0, cantidad - 1) * espacio)
        visibles = [w for w in extras if not w.isHidden()]
        self.setFixedHeight(sum(max(w.minimumHeight(), w.heightForWidth(ancho), w.sizeHint().height())
                                if w is not self._contenedor else w.height() for w in visibles)
                            + max(0, len(visibles) - 1) * self._layout.spacing())
        self._layout_filas.invalidate()
        self._layout.invalidate()

__all__ = ["ContenidoAviso"]
