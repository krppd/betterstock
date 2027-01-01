from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QResizeEvent
from PyQt6.QtWidgets import QWidget

from ui.tema import color

COLOR_SUBIDA = color("verde")
COLOR_BAJADA = color("rojo_serie")
COLOR_IGUAL = color("serie_azul")
COLOR_VACIO = color("tendencia_neutra")
PROPORCION_VACIO = 0.04
MARGEN_EJE_Y = 1.18
ANCHO_POR_ETIQUETA = 47


class _EjeXCategorias:

    def __init__(self) -> None:
        self._items: list[str] = []

    def clear(self) -> None:
        self._items.clear()

    def append(self, item: str) -> None:
        self._items.append(item)

    def categories(self) -> list[str]:
        return list(self._items)


class _ChartProxy:

    def __init__(self, titulo: str) -> None:
        self._titulo = titulo

    def title(self) -> str:
        return self._titulo


def _formatear_eje(valor: float) -> str:
    if valor <= 0:
        return "$0"
    if valor >= 1000:
        return "$" + f"{int(valor):,}".replace(",", ".")
    return f"${int(valor)}"


class GraficoVentas(QWidget):

    def __init__(
        self,
        puntos: list[tuple[str, float]],
        variacion: float | None,
        titulo: str = "Ventas por día",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._puntos = list(puntos)
        self._titulo = titulo
        self._variacion = variacion
        self._eje_x = _EjeXCategorias()
        self._paso = 1
        self._hover: int | None = None
        self.setMinimumHeight(150)
        self.setMouseTracking(True)
        self.actualizar_puntos(puntos, variacion, titulo)

    def chart(self) -> _ChartProxy:
        return _ChartProxy(self._titulo)

    @staticmethod
    def _color(variacion: float | None) -> str:
        if variacion is None:
            return COLOR_IGUAL
        if variacion > 0:
            return COLOR_SUBIDA
        if variacion < 0:
            return COLOR_BAJADA
        return COLOR_IGUAL

    def _paso_etiquetas(self) -> int:
        ancho = self.width()
        if ancho <= 0:
            return 1
        return max(1, math.ceil(len(self._puntos) * ANCHO_POR_ETIQUETA / ancho))

    def _aplicar_etiquetas(self) -> None:
        self._paso = self._paso_etiquetas()
        self._eje_x.clear()
        for indice, (etiqueta, _) in enumerate(self._puntos):
            self._eje_x.append(etiqueta if indice % self._paso == 0 else "")

    def resizeEvent(self, evento: QResizeEvent) -> None:
        super().resizeEvent(evento)
        if self._puntos and self._paso_etiquetas() != self._paso:
            self._aplicar_etiquetas()
        self.update()

    def actualizar_puntos(
        self,
        puntos: list[tuple[str, float]],
        variacion: float | None,
        titulo: str = "Ventas por día",
    ) -> None:
        self._puntos = list(puntos)
        self._variacion = variacion
        self._titulo = titulo
        self._hover = None
        self._aplicar_etiquetas()
        self.update()

    def paintEvent(self, event) -> None:
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.fillRect(self.rect(), QColor(color("blanco")))

        ancho = float(self.width())
        alto = float(self.height())
        izquierda = 58.0
        derecha = 14.0
        arriba = 30.0
        abajo = 30.0
        ancho_util = max(10.0, ancho - izquierda - derecha)
        alto_util = max(10.0, alto - arriba - abajo)

        titulo = QFont()
        titulo.setPointSize(10)
        titulo.setBold(True)
        pintor.setFont(titulo)
        pintor.setPen(QColor(color("texto_oscuro")))
        pintor.drawText(QRectF(0, 4, ancho, 22), Qt.AlignmentFlag.AlignCenter, self._titulo)

        etiqueta = QFont()
        etiqueta.setPointSize(8)
        pintor.setFont(etiqueta)
        max_val = max((valor for _, valor in self._puntos), default=0.0) * MARGEN_EJE_Y or 1.0

        for paso in range(5):
            fraccion = paso / 4.0
            y = arriba + alto_util * (1.0 - fraccion)
            pintor.setPen(QPen(QColor(color("borde_suave")), 1, Qt.PenStyle.DotLine))
            pintor.drawLine(QPointF(izquierda, y), QPointF(izquierda + ancho_util, y))
            pintor.setPen(QColor(color("gris_medio")))
            pintor.drawText(
                QRectF(0, y - 8, izquierda - 8, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                _formatear_eje(max_val * fraccion),
            )

        pintor.setPen(QPen(QColor(color("borde_suave")), 1))
        pintor.drawLine(QPointF(izquierda, arriba), QPointF(izquierda, arriba + alto_util))
        pintor.drawLine(
            QPointF(izquierda, arriba + alto_util),
            QPointF(izquierda + ancho_util, arriba + alto_util),
        )

        if not self._puntos:
            pintor.end()
            return

        cantidad = len(self._puntos)
        slot = ancho_util / cantidad
        proporcion = 0.58 if cantidad > 10 else 0.38
        ancho_barra = slot * proporcion
        col_base = QColor(self._color(self._variacion))
        col_vacio = QColor(COLOR_VACIO)

        for indice, (_, valor) in enumerate(self._puntos):
            centro = izquierda + (indice + 0.5) * slot
            x = centro - ancho_barra / 2.0
            if valor > 0:
                alto_barra = valor / max_val * alto_util
                color_barra = col_base
            else:
                alto_barra = PROPORCION_VACIO * alto_util
                color_barra = col_vacio
            pintor.setPen(QPen(Qt.PenStyle.NoPen))
            pintor.setBrush(color_barra)
            pintor.drawRoundedRect(
                QRectF(x, arriba + alto_util - alto_barra, ancho_barra, alto_barra),
                1.5, 1.5,
            )

        pintor.setFont(etiqueta)
        pintor.setPen(QColor(color("gris_medio")))
        for indice, (texto, _) in enumerate(self._puntos):
            if indice % self._paso != 0:
                continue
            centro = izquierda + (indice + 0.5) * slot
            pintor.drawText(
                QRectF(centro - slot / 2.0, arriba + alto_util + 6, slot, 18),
                Qt.AlignmentFlag.AlignCenter,
                texto,
            )

        if self._hover is not None and 0 <= self._hover < cantidad:
            texto, valor = self._puntos[self._hover]
            if valor >= 1000:
                importe = f"{int(valor):,}".replace(",", ".")
            else:
                importe = f"{int(valor)}"
            leyenda = f"{texto}: ${importe}"
            fuente_leyenda = QFont()
            fuente_leyenda.setPointSize(8)
            fuente_leyenda.setBold(True)
            pintor.setFont(fuente_leyenda)
            medidas = pintor.fontMetrics()
            ancho_caja = float(medidas.horizontalAdvance(leyenda) + 12)
            alto_caja = float(medidas.height() + 6)
            centro = izquierda + (self._hover + 0.5) * slot
            x_caja = min(max(centro - ancho_caja / 2.0, 2.0), max(2.0, ancho - ancho_caja - 2.0))
            alto_barra = (
                valor / max_val * alto_util if valor > 0 else PROPORCION_VACIO * alto_util
            )
            y_caja = max(2.0, arriba + alto_util - alto_barra - alto_caja - 6.0)
            pintor.setPen(QPen(Qt.PenStyle.NoPen))
            pintor.setBrush(QColor(color("texto_oscuro")))
            pintor.drawRoundedRect(QRectF(x_caja, y_caja, ancho_caja, alto_caja), 4.0, 4.0)
            pintor.setPen(QColor(color("blanco")))
            pintor.drawText(
                QRectF(x_caja, y_caja, ancho_caja, alto_caja),
                Qt.AlignmentFlag.AlignCenter,
                leyenda,
            )

        pintor.end()

    def mouseMoveEvent(self, evento) -> None:
        indice = None
        if self._puntos:
            izquierda = 58.0
            derecha = 14.0
            arriba = 30.0
            abajo = 30.0
            ancho_util = max(10.0, float(self.width()) - izquierda - derecha)
            alto_util = max(10.0, float(self.height()) - arriba - abajo)
            x = evento.position().x()
            y = evento.position().y()
            if izquierda <= x <= izquierda + ancho_util and arriba <= y <= arriba + alto_util:
                slot = ancho_util / len(self._puntos)
                indice = min(len(self._puntos) - 1, int((x - izquierda) / slot))
        if indice != self._hover:
            self._hover = indice
            self.update()

    def leaveEvent(self, evento) -> None:
        super().leaveEvent(evento)
        if self._hover is not None:
            self._hover = None
            self.update()
