from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QPoint, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QWidget
from qfluentwidgets import isDarkTheme

from ui.widgets.toast.aviso import desenfocar_pixmap, dibujar_sombra_suave
from ui.widgets.toast.movimiento import Easing, create_motion, spring

MORPH_DEFECTO: dict[str, Any] = {
    "stiffness": 144.0,
    "damping": 14.0,
    "velocity": 2400.0,
    "sizeDuration": 0.32,
    "radiusDuration": 0.7,
    "contentDuration": 0.32,
    "colorDuration": 0.4,
    "colorDelay": 0.15,
    "shadowDuration": 0.6,
    "shadowDelay": 0.05,
    "contentScale": 2.0,
    "contentBlur": 8.0,
    "maxDuration": 1100,
}
MORPH_DEFAULTS = MORPH_DEFECTO

_PATRON_RADIO = re.compile(r"border-radius:\s*(\d+(?:\.\d+)?)\s*px")
_PATRON_BG = re.compile(r"background(?:-color)?:\s*([^;}\n]+)")

_origenes_efectos: dict[int, QGraphicsOpacityEffect] = {}
_origenes_timers: dict[int, QTimer] = {}
_origenes_previos: dict[int, float] = {}

def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t

def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    f = min(1.0, max(0.0, t))
    return QColor(
        round(_lerp(c1.red(), c2.red(), f)),
        round(_lerp(c1.green(), c2.green(), f)),
        round(_lerp(c1.blue(), c2.blue(), f)),
        round(_lerp(c1.alpha(), c2.alpha(), f)),
    )

def _leer_estilo_origen(
    origin: QWidget,
    estilo_origen: Mapping[str, Any] | None,
) -> tuple[QColor, float]:
    bg: QColor | None = None
    radio: float | None = None

    if estilo_origen:
        if "background" in estilo_origen and estilo_origen["background"]:
            cand = QColor(str(estilo_origen["background"]))
            if cand.isValid():
                bg = cand
        if "borderRadius" in estilo_origen and estilo_origen["borderRadius"] is not None:
            m = re.search(r"(\d+(?:\.\d+)?)", str(estilo_origen["borderRadius"]))
            if m:
                radio = float(m.group(1))

    hoja = origin.styleSheet() or ""
    if bg is None:
        m_bg = _PATRON_BG.search(hoja)
        if m_bg:
            cand = QColor(m_bg.group(1).strip())
            if cand.isValid():
                bg = cand

    if bg is None and origin.width() >= 6 and origin.height() >= 6:
        try:
            img = origin.grab().toImage()
            if not img.isNull():
                muestra = img.pixelColor(min(6, img.width() - 1), img.height() // 2)
                if muestra.isValid() and muestra.alpha() > 20:
                    bg = muestra
        except Exception:
            pass

    if bg is None or not bg.isValid():
        bg = origin.palette().button().color()
    if not bg.isValid():
        bg = QColor("#2DBC66")

    if radio is None:
        m_rad = _PATRON_RADIO.search(hoja)
        if m_rad:
            radio = float(m_rad.group(1))
        else:
            radio = 8.0

    return bg, radio

def hide_origin(element: Any) -> None:
    if not isinstance(element, QWidget) or sip.isdeleted(element):
        return
    eid = id(element)
    timer = _origenes_timers.pop(eid, None)
    if timer is not None and not sip.isdeleted(timer):
        timer.stop()
        timer.deleteLater()

    efecto = _origenes_efectos.get(eid)
    if efecto is None or sip.isdeleted(efecto) or element.graphicsEffect() is not efecto:
        # Qt borra el efecto anterior al instalar el nuevo: se conserva
        # su opacidad para recrearlo al restaurar (ver restore_origin).
        previo = element.graphicsEffect()
        if previo is not None and isinstance(previo, QGraphicsOpacityEffect):
            _origenes_previos[eid] = previo.opacity()
        efecto = QGraphicsOpacityEffect(element)
        element.setGraphicsEffect(efecto)
        _origenes_efectos[eid] = efecto
    efecto.setOpacity(0.0)
    element.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

ocultar_origen = hide_origin

def restore_origin(element: Any) -> None:
    eid = id(element)
    if not isinstance(element, QWidget) or sip.isdeleted(element):
        _origenes_efectos.pop(eid, None)
        _origenes_timers.pop(eid, None)
        _origenes_previos.pop(eid, None)
        return
    element.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)

    efecto = _origenes_efectos.get(eid)
    if efecto is None or sip.isdeleted(efecto) or element.graphicsEffect() is not efecto:
        _origenes_efectos.pop(eid, None)
        _origenes_timers.pop(eid, None)
        _origenes_previos.pop(eid, None)
        return

    pasos = 10
    indice = [0]
    timer = QTimer(element)
    timer.setInterval(30)
    _origenes_timers[eid] = timer

    def _paso() -> None:
        if sip.isdeleted(element) or sip.isdeleted(efecto):
            timer.stop()
            _origenes_efectos.pop(eid, None)
            _origenes_timers.pop(eid, None)
            _origenes_previos.pop(eid, None)
            return
        indice[0] += 1
        t = min(1.0, indice[0] / pasos)
        efecto.setOpacity(t)
        if t >= 1.0:
            timer.stop()
            timer.deleteLater()
            _origenes_timers.pop(eid, None)
            _origenes_efectos.pop(eid, None)
            previo = _origenes_previos.pop(eid, None)
            if element.graphicsEffect() is efecto:
                if previo is None:
                    element.setGraphicsEffect(None)
                else:
                    restaurado = QGraphicsOpacityEffect(element)
                    restaurado.setOpacity(previo)
                    element.setGraphicsEffect(restaurado)

    timer.timeout.connect(_paso)
    timer.start()

restaurar_origen = restore_origin

class _PielViajera(QWidget):

    MARGEN = 18

    def __init__(
        self,
        padre: QWidget,
        aviso: Any,
        body_pixmap: QPixmap,
        *,
        from_bg: QColor,
        to_bg: QColor,
        from_radius: float,
        to_radius: float,
        to_width: float,
        to_height: float,
        oscuro: bool,
    ) -> None:
        super().__init__(padre)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setStyleSheet("background: transparent;")

        self._aviso = aviso
        self._body_pm = body_pixmap
        self._from_bg = from_bg
        self._to_bg = to_bg
        self._from_radius = from_radius
        self._to_radius = to_radius
        self._to_width = to_width
        self._to_height = to_height
        self._oscuro = oscuro

        self.estado: dict[str, float] = {
            "x": 0.0,
            "y": 0.0,
            "width": to_width,
            "height": to_height,
            "radius": from_radius,
            "contentScale": 2.0,
            "contentBlur": 8.0,
            "colorT": 0.0,
            "shadowT": 0.0,
        }
        self._ultimo_blur = -1.0
        self._body_blur_pm: QPixmap | None = None

    def actualizar_geometria(self) -> None:
        if sip.isdeleted(self) or sip.isdeleted(self._aviso):
            return
        shell = self._aviso.shell
        shell_pos = (
            self._aviso.shell_pos_logica()
            if hasattr(self._aviso, "shell_pos_logica")
            else shell.pos()
        )
        destino = self._aviso.pos() + shell_pos
        px = round(destino.x() + self.estado["x"] - self.MARGEN)
        py = round(destino.y() + self.estado["y"] - self.MARGEN)
        pw = max(1, round(self.estado["width"] + 2 * self.MARGEN))
        ph = max(1, round(self.estado["height"] + 2 * self.MARGEN))
        self.setGeometry(px, py, pw, ph)
        self.update()

    def paintEvent(self, evento: Any) -> None:
        st = self.estado
        w = max(1.0, st["width"])
        h = max(1.0, st["height"])
        rect = QRectF(self.MARGEN, self.MARGEN, w, h)
        radio = min(float(st["radius"]), min(w, h) / 2.0)

        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        dibujar_sombra_suave(
            pintor,
            rect,
            radio,
            oscuro=self._oscuro,
            factor_alfa=st["shadowT"],
        )

        fondo = _lerp_color(self._from_bg, self._to_bg, st["colorT"])
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.setBrush(fondo)
        pintor.drawRoundedRect(rect, radio, radio)

        if st["colorT"] > 0.01 and not self._body_pm.isNull():
            clip = QPainterPath()
            clip.addRoundedRect(rect, radio, radio)
            pintor.setClipPath(clip)

            blur = max(0.0, float(st["contentBlur"]))
            if blur <= 0.05:
                pm = self._body_pm
            else:
                if self._body_blur_pm is None or abs(self._ultimo_blur - blur) > 0.35:
                    self._body_blur_pm = desenfocar_pixmap(self._body_pm, blur)
                    self._ultimo_blur = blur
                pm = self._body_blur_pm

            pintor.setOpacity(min(1.0, max(0.0, st["colorT"])))
            centro = rect.center()
            pintor.translate(centro)
            escala_c = max(0.1, float(st["contentScale"]))
            pintor.scale(escala_c, escala_c)
            pintor.translate(-centro)

            dpr = max(1.0, pm.devicePixelRatio())
            bw = pm.width() / dpr
            bh = pm.height() / dpr
            bx = rect.left() + (rect.width() - bw) / 2.0
            by = rect.top() + (rect.height() - bh) / 2.0
            pintor.drawPixmap(QRectF(bx, by, bw, bh), pm, QRectF(pm.rect()))

        pintor.end()

@dataclass
class ControlMorph:

    settle: Callable[[], None]

def morph_desde_origen(
    *,
    aviso: Any,
    origin: QWidget,
    origin_style: Mapping[str, Any] | None = None,
    options: Mapping[str, Any] | None = None,
    on_settle: Callable[[], None] | None = None,
) -> ControlMorph:
    config = {**MORPH_DEFECTO, **dict(options or {})}
    padre = aviso.parentWidget()
    if padre is None or sip.isdeleted(origin):
        if on_settle is not None:
            on_settle()
        return ControlMorph(settle=lambda: None)

    shell = aviso.shell
    body = aviso.body
    aviso.ajustar_tamano()
    shell_pos = (
        aviso.shell_pos_logica()
        if hasattr(aviso, "shell_pos_logica")
        else shell.pos()
    )
    shell_pos_en_padre = aviso.pos() + shell_pos

    origin_global = origin.mapToGlobal(QPoint(0, 0))
    origin_en_padre = padre.mapFromGlobal(origin_global)

    from_x = float(origin_en_padre.x() - shell_pos_en_padre.x())
    from_y = float(origin_en_padre.y() - shell_pos_en_padre.y())
    from_w = float(max(1, origin.width()))
    from_h = float(max(1, origin.height()))
    to_w = float(max(1, shell.width()))
    to_h = float(max(1, shell.height()))

    from_bg, from_radius = _leer_estilo_origen(origin, origin_style)
    to_bg = aviso.color_fondo()
    to_radius = aviso.radio_esquina()
    oscuro = bool(isDarkTheme())

    dpr = max(1.0, float(aviso.devicePixelRatioF()))
    body_pm = QPixmap(round(body.width() * dpr), round(body.height() * dpr))
    body_pm.setDevicePixelRatio(dpr)
    body_pm.fill(Qt.GlobalColor.transparent)
    if body.width() > 0 and body.height() > 0:
        body.render(body_pm)

    launch_x = 1 if (origin_en_padre.x() + from_w / 2.0) < padre.width() / 2.0 else -1
    launch_y = 1 if (origin_en_padre.y() + from_h / 2.0) < padre.height() / 2.0 else -1

    overlay = _PielViajera(
        padre,
        aviso,
        body_pm,
        from_bg=from_bg,
        to_bg=to_bg,
        from_radius=from_radius,
        to_radius=to_radius,
        to_width=to_w,
        to_height=to_h,
        oscuro=oscuro,
    )
    overlay.estado.update(
        {
            "x": from_x,
            "y": from_y,
            "width": from_w,
            "height": from_h,
            "radius": from_radius,
            "contentScale": float(config["contentScale"]),
            "contentBlur": float(config["contentBlur"]),
            "colorT": 0.0,
            "shadowT": 0.0,
        }
    )

    aviso.set_morphing(True)
    ocultar_origen(origin)
    overlay.actualizar_geometria()
    overlay.show()
    overlay.raise_()

    asentado = [False]
    timers_locales: list[QTimer] = []

    def _on_change(clave: str, valor: float) -> None:
        if asentado[0] or sip.isdeleted(overlay):
            return
        overlay.estado[clave] = valor
        overlay.actualizar_geometria()

    try:
        motion = create_motion(overlay.estado, on_change=_on_change)
    except Exception:
        if not sip.isdeleted(overlay):
            overlay.hide()
            overlay.deleteLater()
        if not sip.isdeleted(aviso):
            aviso.set_morphing(False)
        restaurar_origen(origin)
        return None

    travel = {
        "stiffness": float(config["stiffness"]),
        "damping": float(config["damping"]),
        "velocity": float(config["velocity"]),
    }
    motion.animate(
        {
            "x": 0.0,
            "y": 0.0,
            "width": to_w,
            "height": to_h,
            "radius": to_radius,
            "contentScale": 1.0,
            "contentBlur": 0.0,
        },
        {
            "x": spring({**travel, "direction": launch_x}),
            "y": spring({**travel, "direction": launch_y}),
            "width": {
                "type": "easing",
                "duration": float(config["sizeDuration"]),
                "ease": Easing.bezier(0.8, 0.3, 0.5, 0.8),
            },
            "height": {
                "type": "easing",
                "duration": float(config["sizeDuration"]),
                "ease": Easing.bezier(0.8, 0.3, 0.5, 0.8),
            },
            "radius": {
                "type": "easing",
                "duration": float(config["radiusDuration"]),
                "ease": Easing.easeOut,
            },
            "contentScale": {
                "type": "easing",
                "duration": float(config["contentDuration"]),
                "ease": Easing.easeOut,
            },
            "contentBlur": {
                "type": "easing",
                "duration": float(config["contentDuration"]),
                "ease": Easing.easeOut,
            },
        },
    )

    def _programar(ms: int, fn: Callable[[], None]) -> None:
        if QCoreApplication.instance() is None:
            return
        t = QTimer(overlay)
        t.setSingleShot(True)
        t.timeout.connect(fn)
        timers_locales.append(t)
        t.start(max(0, ms))

    _programar(
        round(float(config["colorDelay"]) * 1000),
        lambda: motion.animate(
            {"colorT": 1.0},
            {"colorT": {"type": "easing", "duration": float(config["colorDuration"]), "ease": Easing.easeOut}},
        )
        if not asentado[0]
        else None,
    )
    _programar(
        round(float(config["shadowDelay"]) * 1000),
        lambda: motion.animate(
            {"shadowT": 1.0},
            {"shadowT": {"type": "easing", "duration": float(config["shadowDuration"]), "ease": Easing.easeOut}},
        )
        if not asentado[0]
        else None,
    )

    def settle() -> None:
        if asentado[0]:
            return
        asentado[0] = True
        for t in timers_locales:
            if not sip.isdeleted(t):
                t.stop()
        motion.stop()
        if not sip.isdeleted(overlay):
            overlay.hide()
            overlay.deleteLater()
        if not sip.isdeleted(aviso):
            aviso.set_morphing(False)
        restaurar_origen(origin)
        if on_settle is not None:
            on_settle()

    _programar(round(float(config["maxDuration"])), settle)
    return ControlMorph(settle=settle)

morphFromOrigin = morph_desde_origen

__all__ = [
    "MORPH_DEFAULTS",
    "MORPH_DEFECTO",
    "ControlMorph",
    "hide_origin",
    "morphFromOrigin",
    "morph_desde_origen",
    "ocultar_origen",
    "restaurar_origen",
    "restore_origin",
]
