from __future__ import annotations

import weakref
from collections.abc import Callable, Mapping
from typing import Any

from PyQt6 import sip
from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsBlurEffect,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import isDarkTheme

from ui.tema import familia
from ui.widgets.toast.cola import ALIAS_TIPOS, TIPOS
from ui.widgets.toast.contenido import ContenidoAviso, escala_aviso
from ui.widgets.toast.movimiento import Easing, liberar_motion, motion_of, prefers_reduced_motion

MARGEN_SOMBRA = 18
MARGEN_SOMBRA_TOP = 10
RADIO_BASE = 32
HOVER_SCALE = 1.05
HOVER_DURATION = 0.3
HOVER_EASE = Easing.bezier(0.0, 0.0, 0.5, 1.0)

_ICONOS_INTEGRADOS = frozenset({"check_circle", "error", "warning", "info"})

_PALETA_CLARA: dict[str, tuple[str, str]] = {
    "neutral": ("#ffffff", "#1b1b1f"),
    "success": ("#d7f2de", "#0c3a1f"),
    "error": ("#ffdad6", "#410e0b"),
    "warning": ("#ffe08a", "#3f2e00"),
    "info": ("#dfe4ff", "#16215b"),
}

_PALETA_OSCURA: dict[str, tuple[str, str]] = {
    "neutral": ("#1c1b1f", "#e6e1e5"),
    "success": ("#1f4d31", "#b8f0c7"),
    "error": ("#8c1d18", "#ffdad6"),
    "warning": ("#574200", "#ffe08a"),
    "info": ("#2b3a7a", "#dfe4ff"),
}

def _normalizar_variante(tipo: str | None) -> str:
    limpio = (tipo or "neutral").strip().lower()
    limpio = ALIAS_TIPOS.get(limpio, limpio)
    return limpio if limpio in TIPOS else "neutral"

def tokens_variante(
    tipo: str,
    tint: Mapping[str, str] | None = None,
    oscuro: bool | None = None,
) -> dict[str, str]:
    if oscuro is None:
        oscuro = bool(isDarkTheme())
    variante = _normalizar_variante(tipo)
    paleta = _PALETA_OSCURA if oscuro else _PALETA_CLARA
    bg, fg = paleta.get(variante, paleta["neutral"])
    if tint:
        bg = str(tint.get("bg") or bg)
        fg = str(tint.get("fg") or fg)
    borde = "rgba(255, 255, 255, 0.16)" if oscuro else "rgba(0, 0, 0, 0.10)"
    if variante != "neutral":
        acento = _color_css(fg, QColor(paleta[variante][1]))
        borde = f"rgba({acento.red()}, {acento.green()}, {acento.blue()}, 0.32)"
    return {"bg": bg, "fg": fg, "borde": borde}

def dibujar_sombra_suave(
    pintor: QPainter,
    rect: QRectF,
    radio: float,
    *,
    oscuro: bool,
    factor_alfa: float = 1.0,
) -> None:
    alfa = min(1.0, max(0.0, factor_alfa))
    if alfa <= 0.001 or rect.width() <= 0 or rect.height() <= 0:
        return
    pintor.save()
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setPen(Qt.PenStyle.NoPen)

    base_a = (0.50 if oscuro else 0.12) * alfa
    for paso in range(5, 0, -1):
        expand = paso * 2.1
        dy = 2.0 + paso * 0.5
        peso = (6 - paso) / 15.0
        color = QColor(0, 0, 0, round(255 * base_a * peso * 1.4))
        pintor.setBrush(color)
        pintor.drawRoundedRect(
            rect.adjusted(-expand, -expand + dy, expand, expand + dy),
            radio + expand * 0.4,
            radio + expand * 0.4,
        )

    borde_color = (
        QColor(255, 255, 255, round(255 * 0.18 * alfa))
        if oscuro
        else QColor(0, 0, 0, round(255 * 0.14 * alfa))
    )
    pintor.setBrush(Qt.BrushStyle.NoBrush)
    pintor.setPen(QPen(borde_color, 1.0))
    pintor.drawRoundedRect(rect.adjusted(-0.5, -0.5, 0.5, 0.5), radio, radio)
    pintor.restore()

def desenfocar_pixmap(pixmap: QPixmap, radio_blur: float) -> QPixmap:
    if radio_blur <= 0.05 or pixmap.isNull():
        return pixmap
    escena = QGraphicsScene()
    item = QGraphicsPixmapItem(pixmap)
    efecto = QGraphicsBlurEffect()
    efecto.setBlurRadius(float(radio_blur))
    efecto.setBlurHints(QGraphicsBlurEffect.BlurHint.PerformanceHint)
    item.setGraphicsEffect(efecto)
    escena.addItem(item)

    salida = QImage(pixmap.size(), QImage.Format.Format_ARGB32_Premultiplied)
    salida.setDevicePixelRatio(pixmap.devicePixelRatio())
    salida.fill(0)
    pintor = QPainter(salida)
    pintor.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    rect_logico = QRectF(0.0, 0.0, pixmap.width() / pixmap.devicePixelRatio(), pixmap.height() / pixmap.devicePixelRatio())
    escena.render(pintor, rect_logico, rect_logico)
    pintor.end()
    return QPixmap.fromImage(salida)

class IconoAviso(QWidget):

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._nombre: str | None = None
        self._color = QColor("#1b1b1f")
        self._lado = 20
        self.setFixedSize(self._lado, self._lado)

    def configurar(self, nombre: str | None, color_fg: str, escala: float) -> None:
        self._nombre = nombre
        self._color = QColor(color_fg)
        self._lado = max(18, round(20 * escala))
        self.setFixedSize(self._lado, self._lado)
        self.setVisible(bool(nombre))
        self.update()

    def paintEvent(self, evento: Any) -> None:
        if not self._nombre:
            return
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = float(self._lado) / 24.0

        if self._nombre not in _ICONOS_INTEGRADOS:
            fuente = QFont(self.font())
            fuente.setPixelSize(max(13, round(self._lado * 0.85)))
            pintor.setFont(fuente)
            pintor.setPen(self._color)
            pintor.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._nombre)
            pintor.end()
            return

        pintor.scale(s, s)
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.setBrush(self._color)

        if self._nombre == "check_circle":
            camino = QPainterPath()
            camino.setFillRule(Qt.FillRule.OddEvenFill)
            camino.addEllipse(QPointF(12.0, 12.0), 10.0, 10.0)
            til = QPainterPath()
            til.moveTo(10.8, 16.4)
            til.lineTo(6.8, 12.4)
            til.lineTo(8.2, 11.0)
            til.lineTo(10.8, 13.6)
            til.lineTo(16.4, 8.0)
            til.lineTo(17.8, 9.4)
            til.closeSubpath()
            camino.addPath(til)
            pintor.drawPath(camino)
        elif self._nombre == "error":
            camino = QPainterPath()
            camino.setFillRule(Qt.FillRule.OddEvenFill)
            camino.addEllipse(QPointF(12.0, 12.0), 10.0, 10.0)
            camino.addRect(QRectF(11.0, 7.0, 2.0, 6.0))
            camino.addRect(QRectF(11.0, 15.0, 2.0, 2.0))
            pintor.drawPath(camino)
        elif self._nombre == "info":
            camino = QPainterPath()
            camino.setFillRule(Qt.FillRule.OddEvenFill)
            camino.addEllipse(QPointF(12.0, 12.0), 10.0, 10.0)
            camino.addRect(QRectF(11.0, 7.0, 2.0, 2.0))
            camino.addRect(QRectF(11.0, 11.0, 2.0, 6.0))
            pintor.drawPath(camino)
        elif self._nombre == "warning":
            tri = QPainterPath()
            tri.setFillRule(Qt.FillRule.OddEvenFill)
            tri.moveTo(12.0, 2.0)
            tri.lineTo(23.0, 21.0)
            tri.lineTo(1.0, 21.0)
            tri.closeSubpath()
            tri.addRect(QRectF(11.0, 10.0, 2.0, 4.0))
            tri.addRect(QRectF(11.0, 16.0, 2.0, 2.0))
            pintor.drawPath(tri)

        pintor.end()

def _color_css(valor: str, respaldo: QColor) -> QColor:
    texto = (valor or "").strip()
    if texto.startswith("rgba(") and texto.endswith(")"):
        partes = [p.strip() for p in texto[5:-1].split(",")]
        if len(partes) == 4:
            try:
                alfa = float(partes[3])
                a = round(alfa * 255) if alfa <= 1.0 else round(alfa)
                return QColor(
                    round(float(partes[0])),
                    round(float(partes[1])),
                    round(float(partes[2])),
                    max(0, min(255, a)),
                )
            except ValueError:
                pass
    color = QColor(texto)
    return color if color.isValid() else QColor(respaldo)

class _ShellPill(QFrame):

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bg = QColor("#ffffff")
        self._borde = QColor(0, 0, 0, 26)
        self._radio = float(RADIO_BASE)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def configurar_superficie(self, bg: QColor, borde: QColor, radio: float) -> None:
        self._bg = QColor(bg)
        self._borde = QColor(borde)
        self._radio = float(radio)
        self.update()

    def establecer_radio(self, radio: float) -> None:
        if abs(self._radio - float(radio)) > 1e-3:
            self._radio = float(radio)
            self.update()

    def paintEvent(self, evento: Any) -> None:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if rect.width() <= 0 or rect.height() <= 0:
            return
        radio = min(self._radio, min(rect.width(), rect.height()) / 2.0)
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setBrush(self._bg)
        pintor.setPen(QPen(self._borde, 1.0))
        pintor.drawRoundedRect(rect, radio, radio)
        pintor.end()

class _BotoncitoCerrar(QLabel):

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("✕", parent)
        self.setObjectName("cerrar")
        self.setProperty("sbtInteractive", True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAccessibleName("Cerrar aviso")
        self.setToolTip("Cerrar aviso")
        self.al_pulsar: Callable[[], None] | None = None

    def mousePressEvent(self, evento: Any) -> None:
        if evento.button() == Qt.MouseButton.LeftButton and self.al_pulsar is not None:
            self.al_pulsar()
            evento.accept()
            return
        super().mousePressEvent(evento)

class Aviso(QWidget):

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sbt-toast")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowFlags(Qt.WindowType.SubWindow)
        self.setStyleSheet("Aviso#sbt-toast { background: transparent; }")

        self._tipo: str = "neutral"
        self._icono_nombre: str | None = None
        self._tint: Mapping[str, str] | None = None
        self._contenido: QWidget | None = None
        self._posicion: str = "top-center"
        self._z_index: int = 1000
        self._radio_actual: int = RADIO_BASE
        self._radio_efectivo: float = float(RADIO_BASE)
        self._tokens: dict[str, str] = tokens_variante("neutral")
        self._oscuro: bool = bool(isDarkTheme())
        self._reduced_motion: bool | None = None
        self._hover_scale: float = 1.0
        self._hover_activo: bool = False
        self._en_morph: bool = False
        self._estado_transform: dict[str, float] = {
            "x": 0.0,
            "y": 0.0,
            "xPercent": 0.0,
            "yPercent": 0.0,
            "scale": 1.0,
            "opacity": 1.0,
            "blur": 0.0,
        }
        self._base_pos: QPoint = QPoint(0, 0)
        self._cache_pixmap: QPixmap | None = None
        self._cache_blur_pixmap: QPixmap | None = None
        self._cache_blur_radio: float = -1.0

        self.al_entrar: Callable[[], None] | None = None
        self.al_salir: Callable[[], None] | None = None
        self.al_cerrar: Callable[[], None] | None = None

        self._shell = _ShellPill(self)
        self._shell.setObjectName("sbt-shell")
        self._shell.move(MARGEN_SOMBRA, MARGEN_SOMBRA_TOP)

        layout_shell = QVBoxLayout(self._shell)
        layout_shell.setContentsMargins(0, 0, 0, 0)
        layout_shell.setSpacing(0)

        self._body = QWidget(self._shell)
        self._body.setObjectName("sbt-body")
        self._body.setStyleSheet("QWidget#sbt-body { background: transparent; }")
        layout_shell.addWidget(self._body)

        self._interior = QHBoxLayout(self._body)
        self._interior.setSpacing(10)

        self._icono = IconoAviso(self._body)
        self._interior.addWidget(self._icono, 0, Qt.AlignmentFlag.AlignVCenter)

        self._columna = QVBoxLayout()
        self._columna.setContentsMargins(0, 0, 0, 0)
        self._columna.setSpacing(2)

        self._titulo = QLabel("", self._body)
        self._titulo.setObjectName("titulo")
        self._titulo.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._titulo.setWordWrap(True)
        self._columna.addWidget(self._titulo)

        self._cuerpo = QLabel("", self._body)
        self._cuerpo.setObjectName("cuerpo")
        self._cuerpo.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._cuerpo.setWordWrap(True)
        self._columna.addWidget(self._cuerpo)

        self._extra = QWidget(self._body)
        self._extra.setStyleSheet("background: transparent;")
        self._layout_extra = QVBoxLayout(self._extra)
        self._layout_extra.setContentsMargins(0, 0, 0, 0)
        self._layout_extra.setSpacing(0)
        self._extra.setVisible(False)
        self._columna.addWidget(self._extra)

        self._interior.addLayout(self._columna, 1)

        self._cerrar = _BotoncitoCerrar(self._body)
        self._cerrar.al_pulsar = self._al_pulsar_cerrar
        self._interior.addWidget(self._cerrar, 0, Qt.AlignmentFlag.AlignTop)

        self._hover_proxy = _HoverProxy(self)
        self._hover_ctrl = motion_of(self._hover_proxy)

        def _liberar_hover(_obj: Any = None, *, proxy: _HoverProxy = self._hover_proxy) -> None:
            liberar_motion(proxy)

        self.destroyed.connect(_liberar_hover)
        self.aplicar_estilo("neutral")
        self.hide()

    @property
    def shell(self) -> QFrame:
        return self._shell

    @property
    def body(self) -> QWidget:
        return self._body

    @property
    def z_index(self) -> int:
        return self._z_index

    @z_index.setter
    def z_index(self, valor: int) -> None:
        self._z_index = int(valor)

    def set_reduced_motion(self, valor: bool | None) -> None:
        self._reduced_motion = valor
        if valor and self._hover_activo:
            self._hover_ctrl.kill().set({"scale": 1.0})
        self._hover_ctrl.set_reduced_motion(valor)

    def set_posicion(self, posicion: str) -> None:
        self._posicion = posicion
        self.update()

    def set_base_pos(self, pos: QPoint) -> None:
        self._base_pos = QPoint(pos)
        self._aplicar_geometria_actual()

    def shell_pos_logica(self) -> QPoint:
        return QPoint(MARGEN_SOMBRA, MARGEN_SOMBRA_TOP)

    def rect_shell_logico(self) -> QRectF:
        return QRectF(
            float(MARGEN_SOMBRA),
            float(MARGEN_SOMBRA_TOP),
            float(self._shell.width()),
            float(self._shell.height()),
        )

    def _rect_cerrar_en_aviso(self) -> QRectF | None:
        if self._cerrar.isHidden() or self._en_morph:
            return None
        pos_en_aviso = self._cerrar.pos() + self._body.pos() + self.shell_pos_logica()
        rect = QRectF(
            float(pos_en_aviso.x()),
            float(pos_en_aviso.y()),
            float(self._cerrar.width()),
            float(self._cerrar.height()),
        )
        escala = self._escala_visual()
        if abs(escala - 1.0) >= 1e-3:
            centro = self.rect_shell_logico().center()
            rect = QRectF(
                centro.x() + (rect.left() - centro.x()) * escala,
                centro.y() + (rect.top() - centro.y()) * escala,
                rect.width() * escala,
                rect.height() * escala,
            )
        return rect.adjusted(-4.0, -4.0, 4.0, 4.0)

    def es_punto_interactivo(self, pos: QPoint) -> bool:
        rect = self._rect_cerrar_en_aviso()
        return rect is not None and rect.contains(QPointF(pos))

    def set_morphing(self, activo: bool) -> None:
        self._en_morph = activo
        if activo:
            self._hover_activo = False
            self._hover_ctrl.set({"scale": 1.0})
            self._hover_scale = 1.0
        self._sincronizar_visibilidad_shell()
        self.update()

    def color_fondo(self) -> QColor:
        return QColor(self._tokens["bg"])

    def radio_esquina(self) -> float:
        w = max(1, self._shell.width())
        h = max(1, self._shell.height())
        return float(min(self._radio_efectivo, min(w, h) / 2.0))

    def _al_pulsar_cerrar(self) -> None:
        if self.al_cerrar is not None:
            self.al_cerrar()

    def _invalidar_cache(self) -> None:
        self._cache_pixmap = None
        self._cache_blur_pixmap = None
        self._cache_blur_radio = -1.0

    def enterEvent(self, evento: Any) -> None:
        if not self._en_morph:
            self.establecer_hover(True)
        if self.al_entrar is not None:
            self.al_entrar()
        super().enterEvent(evento)

    def leaveEvent(self, evento: Any) -> None:
        self.establecer_hover(False)
        if self.al_salir is not None:
            self.al_salir()
        super().leaveEvent(evento)

    def establecer_hover(self, activo: bool) -> None:
        if self._hover_activo == activo:
            return
        self._hover_activo = activo
        if prefers_reduced_motion(self._reduced_motion):
            self._hover_ctrl.set({"scale": 1.0})
            self._hover_scale = 1.0
            return
        objetivo = HOVER_SCALE if activo and not self._en_morph else 1.0
        self._hover_ctrl.to(
            {"scale": objetivo},
            {"duration": HOVER_DURATION, "ease": HOVER_EASE},
        )

    def _al_cambiar_hover(self, scale: float) -> None:
        self._hover_scale = float(scale)
        self._sincronizar_visibilidad_shell()
        self.update()

    def aplicar_transformacion(self, estado: Mapping[str, float]) -> None:
        self._estado_transform = dict(estado)
        self._aplicar_geometria_actual()
        self._sincronizar_visibilidad_shell()
        self.update()

    def _aplicar_geometria_actual(self) -> None:
        st = self._estado_transform
        dx = st.get("x", 0.0) + st.get("xPercent", 0.0) * self.width() / 100.0
        dy = st.get("y", 0.0) + st.get("yPercent", 0.0) * self.height() / 100.0
        destino = QPoint(round(self._base_pos.x() + dx), round(self._base_pos.y() + dy))
        if self.pos() != destino:
            self.move(destino)

    def _escala_visual(self) -> float:
        return max(0.05, float(self._estado_transform.get("scale", 1.0)) * self._hover_scale)

    def _usa_pintado_offscreen(self) -> bool:
        if self._en_morph:
            return True
        st = self._estado_transform
        escala = self._escala_visual()
        blur = st.get("blur", 0.0)
        opacidad = st.get("opacity", 1.0)
        return abs(escala - 1.0) >= 1e-3 or blur > 0.05 or opacidad < 0.999

    def _sincronizar_visibilidad_shell(self) -> None:
        destino = (
            QPoint(-10000, -10000)
            if self._usa_pintado_offscreen()
            else self.shell_pos_logica()
        )
        if self._shell.pos() != destino:
            self._shell.move(destino)

    def repintar_tema(self) -> None:
        self.aplicar_estilo(self._tipo, tint=self._tint)

    def aplicar_estilo(
        self,
        tipo: str,
        tint: Mapping[str, str] | None = None,
    ) -> None:
        self._tipo = _normalizar_variante(tipo)
        self._tint = tint
        self._oscuro = bool(isDarkTheme())
        tokens = tokens_variante(self._tipo, tint=tint, oscuro=self._oscuro)
        self._tokens = tokens

        escala = escala_aviso()
        self._radio_actual = max(14, round(RADIO_BASE * escala))
        tam_titulo = round(10.5 * escala)
        tam_cuerpo = round(10.5 * escala)
        tam_cerrar = round(10 * escala)
        pad_h = round(16 * escala)
        pad_v = round(11 * escala)
        fuente = f"'{familia()}'"

        fg_color = QColor(tokens["fg"])
        hover_cerrar = (
            f"rgba({fg_color.red()}, {fg_color.green()}, {fg_color.blue()}, 0.14)"
        )
        fg_tenue = (
            f"rgba({fg_color.red()}, {fg_color.green()}, {fg_color.blue()}, 0.72)"
        )

        bg_color = _color_css(tokens["bg"], QColor("#1c1b1f" if self._oscuro else "#ffffff"))
        borde_respaldo = QColor(255, 255, 255, 41) if self._oscuro else QColor(0, 0, 0, 26)
        borde_color = _color_css(tokens["borde"], borde_respaldo)
        self._shell.configurar_superficie(bg_color, borde_color, float(self._radio_actual))

        self._shell.setStyleSheet(
            "QFrame#sbt-shell { background: transparent; border: none; }"
            f"QLabel#titulo {{ color: {tokens['fg']};"
            f" font-size: {tam_titulo}pt; font-weight: 600; font-family: {fuente};"
            f" background: transparent; }}"
            f"QLabel#cuerpo {{ color: {tokens['fg']};"
            f" font-size: {tam_cuerpo}pt; font-family: {fuente};"
            f" background: transparent; }}"
            f"QLabel#cerrar {{ color: {fg_tenue};"
            f" font-size: {tam_cerrar}pt; font-family: {fuente};"
            f" background: transparent;"
            f" border-radius: {max(10, round(12 * escala))}px; padding: 2px 5px; }}"
            f"QLabel#cerrar:hover {{ color: {tokens['fg']};"
            f" background-color: {hover_cerrar}; }}"
        )
        self._interior.setContentsMargins(pad_h, pad_v, pad_h, pad_v)
        self._interior.setSpacing(round(10 * escala))
        self._columna.setSpacing(round(2 * escala))
        self._cerrar.setFixedSize(max(24, round(24 * escala)), max(24, round(24 * escala)))
        self._icono.configurar(self._icono_nombre, tokens["fg"], escala)
        if isinstance(self._contenido, ContenidoAviso):
            self._contenido.actualizar_tema(
                tokens["fg"], color_texto=tokens["fg"], color_intro=fg_tenue
            )
        self._invalidar_cache()
        self.update()

    def _colocar_contenido(self, contenido: QWidget | None) -> None:
        if contenido is self._contenido:
            return
        if contenido is not None and sip.isdeleted(contenido):
            return
        if self._contenido is not None:
            if isinstance(self._contenido, ContenidoAviso):
                self._contenido.filas_actualizadas.disconnect(self.ajustar_tamano)
            self._layout_extra.removeWidget(self._contenido)
            self._contenido.setParent(None)
            self._contenido.deleteLater()
            self._contenido = None
        if contenido is not None:
            self._layout_extra.addWidget(contenido)
            self._contenido = contenido
            if isinstance(contenido, ContenidoAviso):
                contenido.filas_actualizadas.connect(self.ajustar_tamano)
                fg = self._tokens["fg"]
                fg_c = QColor(fg)
                fg_tenue = f"rgba({fg_c.red()}, {fg_c.green()}, {fg_c.blue()}, 0.72)"
                contenido.actualizar_tema(fg, color_texto=fg, color_intro=fg_tenue)
            self._extra.setVisible(True)
        else:
            self._extra.setVisible(False)
        self._interior.setAlignment(
            self._icono,
            Qt.AlignmentFlag.AlignTop
            if contenido is not None
            else Qt.AlignmentFlag.AlignVCenter,
        )

    def _leer(self, datos: Any, nombre: str, defecto: Any = None) -> Any:
        if isinstance(datos, Mapping):
            return datos.get(nombre, defecto)
        return getattr(datos, nombre, defecto)

    def preparar(self, datos: Any) -> None:
        self._icono_nombre = self._leer(datos, "icono", self._leer(datos, "icon"))
        tipo = self._leer(datos, "tipo", self._leer(datos, "variant", "neutral"))
        tint = self._leer(datos, "tint")
        self.aplicar_estilo(tipo, tint=tint)

        titulo = self._leer(datos, "titulo")
        self._titulo.setText(str(titulo) if titulo else "")
        self._titulo.setVisible(bool(titulo))

        contenido = self._leer(datos, "contenido")
        if contenido is not None and not isinstance(contenido, QWidget):
            contenido = None
        self._colocar_contenido(contenido)

        mensaje = self._leer(datos, "mensaje", self._leer(datos, "message", ""))
        self._cuerpo.setText("" if contenido is not None else str(mensaje or ""))
        self._cuerpo.setVisible(contenido is None and bool(mensaje))

        closable = bool(self._leer(datos, "closable", False))
        self._cerrar.setVisible(closable)
        self._interior.setAlignment(
            self._cerrar,
            Qt.AlignmentFlag.AlignTop
            if (contenido is not None or bool(titulo))
            else Qt.AlignmentFlag.AlignVCenter,
        )

        nombre = str(titulo or mensaje or "")
        self.setAccessibleName(nombre)
        if titulo and mensaje:
            self.setAccessibleDescription(str(mensaje))
        else:
            self.setAccessibleDescription("")

        self.ajustar_tamano()
        self._invalidar_cache()

    def ajustar_tamano(self) -> None:
        ancho_total = self.width() if self.width() > 0 else max(
            2 * MARGEN_SOMBRA + 200,
            self._shell.sizeHint().width() + 2 * MARGEN_SOMBRA,
        )
        shell_w = max(1, ancho_total - 2 * MARGEN_SOMBRA)
        self._shell.setFixedWidth(shell_w)
        margenes = self._interior.contentsMargins()
        columna_w = shell_w - margenes.left() - margenes.right()
        for lateral in (self._icono, self._cerrar):
            if not lateral.isHidden():
                columna_w -= lateral.width() + self._interior.spacing()
        columna_w = max(1, columna_w)
        if isinstance(self._contenido, ContenidoAviso):
            padre = self.parentWidget()
            limite = round(padre.height() * 0.55) if padre else 500
            extras = margenes.top() + margenes.bottom()
            if not self._titulo.isHidden():
                extras += self._titulo.heightForWidth(columna_w) + self._columna.spacing()
            presupuesto = limite - MARGEN_SOMBRA_TOP - MARGEN_SOMBRA - extras
            self._contenido.distribuir(columna_w, presupuesto)
            shell_h = extras + self._contenido.height()
        else:
            shell_h = self._interior.heightForWidth(shell_w)
            if shell_h < 0:
                shell_h = self._interior.sizeHint().height()
        for caja in (self._layout_extra, self._columna, self._interior, self._shell.layout()):
            caja.invalidate()
        shell_h = max(1, shell_h)
        self._shell.setFixedHeight(shell_h)
        self._shell.layout().activate()
        self._interior.activate()
        total_h = MARGEN_SOMBRA_TOP + shell_h + MARGEN_SOMBRA
        self.setFixedHeight(total_h)
        if self.width() != ancho_total or self.height() != total_h:
            self.resize(ancho_total, total_h)
        self._sincronizar_visibilidad_shell()
        radio_cap = max(12, min(self._radio_actual, shell_h // 2))
        self._radio_efectivo = float(radio_cap)
        if shell_h > 0:
            self._shell.establecer_radio(float(radio_cap))
        self._invalidar_cache()

    def _origen_transform(self, rect_shell: QRectF) -> QPointF:
        if self._posicion.startswith("bottom"):
            y = rect_shell.bottom()
        else:
            y = rect_shell.top()
        if self._posicion.endswith("left"):
            x = rect_shell.left()
        elif self._posicion.endswith("right"):
            x = rect_shell.right()
        else:
            x = rect_shell.center().x()
        return QPointF(x, y)

    def _obtener_pixmap_shell(self, blur: float) -> QPixmap:
        tam = self._shell.size()
        dpr = max(1.0, float(self.devicePixelRatioF()))
        if (
            self._cache_pixmap is None
            or self._cache_pixmap.size() != tam * dpr
        ):
            pm = QPixmap(round(tam.width() * dpr), round(tam.height() * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.GlobalColor.transparent)
            self._shell.render(pm)
            self._cache_pixmap = pm
            self._cache_blur_pixmap = None
            self._cache_blur_radio = -1.0

        if blur <= 0.05:
            return self._cache_pixmap
        if self._cache_blur_pixmap is None or abs(self._cache_blur_radio - blur) > 0.2:
            self._cache_blur_pixmap = desenfocar_pixmap(self._cache_pixmap, blur)
            self._cache_blur_radio = blur
        return self._cache_blur_pixmap

    def paintEvent(self, evento: Any) -> None:
        if self._en_morph:
            return
        st = self._estado_transform
        opacidad = min(1.0, max(0.0, float(st.get("opacity", 1.0))))
        if opacidad <= 0.001:
            return

        rect_shell = self.rect_shell_logico()
        if rect_shell.width() <= 0 or rect_shell.height() <= 0:
            return
        radio = min(float(self._radio_actual), min(rect_shell.width(), rect_shell.height()) / 2.0)

        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        if not self._usa_pintado_offscreen():
            dibujar_sombra_suave(pintor, rect_shell, radio, oscuro=self._oscuro, factor_alfa=1.0)
            pintor.end()
            return

        pintor.setOpacity(opacidad)
        escala_pila = max(0.05, float(st.get("scale", 1.0)))
        if abs(escala_pila - 1.0) >= 1e-3:
            origen = self._origen_transform(rect_shell)
            pintor.translate(origen)
            pintor.scale(escala_pila, escala_pila)
            pintor.translate(-origen)
        if abs(self._hover_scale - 1.0) >= 1e-3:
            centro = rect_shell.center()
            pintor.translate(centro)
            pintor.scale(self._hover_scale, self._hover_scale)
            pintor.translate(-centro)

        blur = float(st.get("blur", 0.0))
        dibujar_sombra_suave(
            pintor,
            rect_shell,
            radio,
            oscuro=self._oscuro,
            factor_alfa=max(0.0, 1.0 - blur * 0.08),
        )
        pixmap = self._obtener_pixmap_shell(blur)
        pintor.drawPixmap(QRect(round(rect_shell.left()), round(rect_shell.top()), self._shell.width(), self._shell.height()), pixmap)
        pintor.end()

    def mousePressEvent(self, evento: Any) -> None:
        if (
            self._usa_pintado_offscreen()
            and evento.button() == Qt.MouseButton.LeftButton
            and self.es_punto_interactivo(evento.position().toPoint())
        ):
            self._al_pulsar_cerrar()
            evento.accept()
            return
        super().mousePressEvent(evento)

    def resizeEvent(self, evento: Any) -> None:
        self._invalidar_cache()
        self._sincronizar_visibilidad_shell()
        super().resizeEvent(evento)

    def closeEvent(self, evento: Any) -> None:
        if not sip.isdeleted(self):
            self._hover_ctrl.kill()
            liberar_motion(self._hover_proxy)
        super().closeEvent(evento)

class _HoverProxy:

    def __init__(self, aviso: Aviso) -> None:
        self._aviso_ref: weakref.ref[Aviso] = weakref.ref(aviso)

    def aplicar_transformacion(self, estado: Mapping[str, float]) -> None:
        aviso = self._aviso_ref()
        if aviso is not None and not sip.isdeleted(aviso):
            aviso._al_cambiar_hover(float(estado.get("scale", 1.0)))

__all__ = [
    "HOVER_SCALE",
    "MARGEN_SOMBRA",
    "RADIO_BASE",
    "Aviso",
    "IconoAviso",
    "desenfocar_pixmap",
    "dibujar_sombra_suave",
    "tokens_variante",
]
