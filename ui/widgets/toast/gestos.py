from __future__ import annotations

import weakref
from collections.abc import Callable, Mapping
from typing import Any

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from PyQt6.QtGui import QInputDevice, QPointingDevice
from PyQt6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QLineEdit,
    QPlainTextEdit,
    QSlider,
    QTextEdit,
    QWidget,
)

GESTOS_DEFECTO: dict[str, Any] = {
    "swipeThreshold": 48,
    "wheelThreshold": 80,
    "expandDragThreshold": 24,
    "downwardResistance": 0.15,
    "fadeDistance": 120,
    "wheelEndDelay": 140,
}
GESTURE_DEFAULTS = GESTOS_DEFECTO

_CONTROLES_INTERACTIVOS = (
    QAbstractButton,
    QLineEdit,
    QTextEdit,
    QPlainTextEdit,
    QComboBox,
    QAbstractSpinBox,
    QSlider,
)

def _leer_handler(handlers: Any, *nombres: str) -> Callable[..., Any]:
    for nombre in nombres:
        if isinstance(handlers, Mapping) and nombre in handlers:
            return handlers[nombre]
        if hasattr(handlers, nombre):
            return getattr(handlers, nombre)
    return lambda *_a, **_kw: None

def _es_interactivo(widget_raiz: QWidget, objetivo: QWidget | None) -> bool:
    actual = objetivo
    while actual is not None:
        if actual.objectName() == "cerrar" or actual.property("sbtInteractive"):
            return True
        if isinstance(actual, _CONTROLES_INTERACTIVOS):
            return True
        if actual is widget_raiz:
            break
        actual = actual.parentWidget()
    return False

class GestosAviso(QObject):

    def __init__(
        self,
        widget: QWidget,
        handlers: Any,
        opciones: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(widget)
        self._widget_ref: weakref.ref[QWidget] = weakref.ref(widget)
        self._config = {**GESTOS_DEFECTO, **dict(opciones or {})}

        self._is_locked = _leer_handler(handlers, "is_locked", "isLocked")
        self._on_start = _leer_handler(handlers, "on_start", "onStart")
        self._on_move = _leer_handler(handlers, "on_move", "onMove")
        self._on_cancel = _leer_handler(handlers, "on_cancel", "onCancel")
        self._on_dismiss = _leer_handler(handlers, "on_dismiss", "onDismiss")
        self._on_toggle_expand = _leer_handler(handlers, "on_toggle_expand", "onToggleExpand")

        self._drag: dict[str, Any] | None = None
        self._wheel: dict[str, Any] | None = None
        self._mouse_grabbed = False
        self._filtro_global_instalado = False
        self._limpio = False

        self._wheel_timer = QTimer(self)
        self._wheel_timer.setSingleShot(True)
        self._wheel_timer.timeout.connect(self._terminar_rueda)

        widget.setMouseTracking(True)
        widget.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents, True)
        widget.installEventFilter(self)

    @property
    def _widget(self) -> QWidget | None:
        return self._widget_ref()

    def _soltar_mouse(self) -> None:
        widget = self._widget
        if self._mouse_grabbed and widget is not None and not sip.isdeleted(widget):
            try:
                if QWidget.mouseGrabber() is widget:
                    widget.releaseMouse()
            except RuntimeError:
                pass
        self._mouse_grabbed = False

    def _instalar_filtro_rueda(self) -> None:
        if self._filtro_global_instalado:
            return
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            self._filtro_global_instalado = True

    def _quitar_filtro_rueda(self) -> None:
        if not self._filtro_global_instalado:
            return
        app = QApplication.instance()
        if app is not None:
            try:
                app.removeEventFilter(self)
            except RuntimeError:
                pass
        self._filtro_global_instalado = False

    def al_presionar(
        self,
        y: float,
        *,
        boton_izquierdo: bool = True,
        interactivo: bool = False,
        tipo_puntero: str = "mouse",
    ) -> bool:
        if not boton_izquierdo or self._is_locked() or interactivo:
            return False
        self._drag = {"start_y": float(y), "pointer_type": tipo_puntero}
        self._on_start()
        return True

    def al_mover(self, y: float) -> float | None:
        if self._drag is None:
            return None
        raw = float(y) - self._drag["start_y"]
        if raw < 0.0:
            offset = raw
        elif self._drag["pointer_type"] == "touch":
            offset = raw * float(self._config["downwardResistance"])
        else:
            offset = 0.0
        self._on_move(offset)
        return offset

    def al_soltar(self, y: float) -> str | None:
        if self._drag is None:
            return None
        pointer_type = self._drag["pointer_type"]
        delta = float(y) - self._drag["start_y"]
        self._drag = None

        if delta < -float(self._config["swipeThreshold"]):
            self._on_dismiss()
            return "dismiss"
        if pointer_type == "touch" and delta > float(self._config["expandDragThreshold"]):
            self._on_toggle_expand()
            return "expand"
        self._on_cancel()
        return "cancel"

    def al_rueda(self, delta_y: float) -> bool:
        if self._wheel is None:
            if self._is_locked() or self._drag is not None:
                return False
            self._wheel = {"offset": 0.0}
            self._instalar_filtro_rueda()
            self._on_start()
        self._wheel["offset"] = min(0.0, self._wheel["offset"] - float(delta_y))
        self._on_move(self._wheel["offset"])
        self._wheel_timer.start(max(1, int(self._config["wheelEndDelay"])))
        return True

    def _terminar_rueda(self) -> None:
        if self._wheel is None:
            return
        offset = self._wheel["offset"]
        self._wheel = None
        self._wheel_timer.stop()
        self._quitar_filtro_rueda()
        if offset < -float(self._config["wheelThreshold"]):
            self._on_dismiss()
        else:
            self._on_cancel()

    def _delta_de_rueda(self, evento: Any) -> float:
        pixel = evento.pixelDelta().y()
        if pixel != 0:
            return -float(pixel)
        angulo = evento.angleDelta().y()
        if angulo == 0:
            return 0.0
        return -float(angulo) * (40.0 / 120.0)

    def _tipo_puntero_mouse(self, evento: Any) -> str:
        device_type = getattr(evento, "deviceType", None)
        if callable(device_type) and device_type() == QInputDevice.DeviceType.TouchScreen:
            return "touch"
        pointer_type = getattr(evento, "pointerType", None)
        if callable(pointer_type) and pointer_type() == QPointingDevice.PointerType.Finger:
            return "touch"
        return "mouse"

    def _pos_local_y_global(self, evento: Any) -> tuple[QPoint, float]:
        pos_f = evento.position()
        glob_f = evento.globalPosition()
        return QPoint(round(pos_f.x()), round(pos_f.y())), float(glob_f.y())

    def eventFilter(self, objeto: QObject, evento: QEvent) -> bool:
        if self._limpio:
            return False
        widget = self._widget
        if widget is None or sip.isdeleted(widget):
            return False
        tipo = evento.type()

        if objeto is not widget:
            if tipo == QEvent.Type.Wheel and self._wheel is not None:
                evento.accept()
                self.al_rueda(self._delta_de_rueda(evento))
                return True
            return False

        if tipo == QEvent.Type.MouseButtonPress:
            local, glob_y = self._pos_local_y_global(evento)
            objetivo = widget.childAt(local)
            punto_interactivo = getattr(widget, "es_punto_interactivo", None)
            interactivo = _es_interactivo(widget, objetivo) or (
                callable(punto_interactivo) and bool(punto_interactivo(local))
            )
            if self.al_presionar(
                glob_y,
                boton_izquierdo=evento.button() == Qt.MouseButton.LeftButton,
                interactivo=interactivo,
                tipo_puntero=self._tipo_puntero_mouse(evento),
            ):
                if widget.isVisible() and QApplication.platformName() != "wayland":
                    try:
                        widget.grabMouse()
                        self._mouse_grabbed = True
                    except RuntimeError:
                        self._mouse_grabbed = False
                return True
            return False

        if tipo == QEvent.Type.MouseMove and self._drag is not None:
            _, glob_y = self._pos_local_y_global(evento)
            self.al_mover(glob_y)
            return True

        if tipo == QEvent.Type.MouseButtonRelease and self._drag is not None:
            _, glob_y = self._pos_local_y_global(evento)
            self._soltar_mouse()
            self.al_soltar(glob_y)
            return True

        if tipo == QEvent.Type.TouchBegin:
            puntos = evento.points()
            if not puntos:
                return False
            punto = puntos[0]
            local = QPoint(round(punto.position().x()), round(punto.position().y()))
            interactivo = _es_interactivo(widget, widget.childAt(local))
            if self.al_presionar(
                float(punto.globalPosition().y()),
                boton_izquierdo=True,
                interactivo=interactivo,
                tipo_puntero="touch",
            ):
                evento.accept()
                return True
            return False

        if tipo == QEvent.Type.TouchUpdate and self._drag is not None:
            puntos = evento.points()
            if puntos:
                self.al_mover(float(puntos[0].globalPosition().y()))
                evento.accept()
                return True
            return False

        if tipo in (QEvent.Type.TouchEnd, QEvent.Type.TouchCancel) and self._drag is not None:
            puntos = evento.points()
            y = float(puntos[0].globalPosition().y()) if puntos else self._drag["start_y"]
            self.al_soltar(y)
            evento.accept()
            return True

        if tipo == QEvent.Type.Wheel:
            delta = self._delta_de_rueda(evento)
            if self.al_rueda(delta):
                evento.accept()
                return True
            return False

        return False

    def cleanup(self) -> None:
        if self._limpio:
            return
        self._limpio = True
        self._drag = None
        self._wheel = None
        if not sip.isdeleted(self._wheel_timer):
            self._wheel_timer.stop()
        self._quitar_filtro_rueda()
        self._soltar_mouse()
        widget = self._widget
        if widget is not None and not sip.isdeleted(widget):
            try:
                widget.removeEventFilter(self)
            except RuntimeError:
                pass

def attach_gestures(
    widget: QWidget,
    handlers: Any,
    opciones: Mapping[str, Any] | None = None,
) -> Callable[[], None]:
    gestos = GestosAviso(widget, handlers, opciones)
    return gestos.cleanup

__all__ = ["GESTOS_DEFECTO", "GESTURE_DEFAULTS", "GestosAviso", "attach_gestures"]
