from __future__ import annotations

import math

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent, QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QPushButton, QWidget

from ui.widgets.toast.gestos import GESTOS_DEFECTO, GestosAviso

def _handlers_registro(locked: bool = False):
    eventos: list[tuple[str, float | None]] = []
    handlers = {
        "is_locked": lambda: locked,
        "on_start": lambda: eventos.append(("start", None)),
        "on_move": lambda offset: eventos.append(("move", offset)),
        "on_cancel": lambda: eventos.append(("cancel", None)),
        "on_dismiss": lambda: eventos.append(("dismiss", None)),
        "on_toggle_expand": lambda: eventos.append(("toggle", None)),
    }
    return handlers, eventos

def test_drag_hacia_arriba_superando_umbral_descarta(aplicacion_global) -> None:
    widget = QWidget()
    widget.resize(300, 80)
    handlers, eventos = _handlers_registro()
    gestos = GestosAviso(widget, handlers)

    assert gestos.al_presionar(200.0) is True
    offset = gestos.al_mover(140.0)
    assert offset == -60.0
    resultado = gestos.al_soltar(140.0)
    assert resultado == "dismiss"
    assert [e[0] for e in eventos] == ["start", "move", "dismiss"]

    gestos.cleanup()
    widget.deleteLater()

def test_drag_corto_cancela_y_mouse_abajo_se_clampa_a_cero(aplicacion_global) -> None:
    widget = QWidget()
    handlers, eventos = _handlers_registro()
    gestos = GestosAviso(widget, handlers)

    gestos.al_presionar(100.0, tipo_puntero="mouse")
    assert gestos.al_mover(140.0) == 0.0
    assert gestos.al_mover(70.0) == -30.0
    assert gestos.al_soltar(70.0) == "cancel"
    assert eventos[-1] == ("cancel", None)

    gestos.cleanup()
    widget.deleteLater()

def test_touch_hacia_abajo_aplica_resistencia_y_expande(aplicacion_global) -> None:
    widget = QWidget()
    handlers, eventos = _handlers_registro()
    gestos = GestosAviso(widget, handlers)

    gestos.al_presionar(100.0, tipo_puntero="touch")
    offset = gestos.al_mover(140.0)
    assert math.isclose(offset, 40.0 * GESTOS_DEFECTO["downwardResistance"])
    assert gestos.al_soltar(140.0) == "expand"
    assert eventos[-1] == ("toggle", None)

    gestos.cleanup()
    widget.deleteLater()

def test_ignora_gestos_si_esta_bloqueado_o_sobre_control_interactivo(aplicacion_global) -> None:
    padre = QWidget()
    padre.resize(400, 200)
    toast = QWidget(padre)
    toast.setGeometry(20, 20, 300, 60)
    boton = QPushButton("Cerrar", toast)
    boton.setGeometry(240, 10, 40, 30)
    padre.show()

    handlers_lock, ev_lock = _handlers_registro(locked=True)
    g_lock = GestosAviso(toast, handlers_lock)
    assert g_lock.al_presionar(100.0) is False
    assert ev_lock == []
    g_lock.cleanup()

    handlers, ev = _handlers_registro(locked=False)
    g = GestosAviso(toast, handlers)
    QTest.mousePress(boton, Qt.MouseButton.LeftButton)
    assert ev == []
    g.cleanup()
    padre.close()
    padre.deleteLater()

def test_wheel_acumula_captura_global_y_descarta(aplicacion_global) -> None:
    padre = QWidget()
    padre.resize(400, 300)
    toast = QWidget(padre)
    toast.setGeometry(20, 20, 300, 60)
    otro = QWidget(padre)
    otro.setGeometry(20, 150, 300, 100)
    padre.show()

    handlers, eventos = _handlers_registro()
    gestos = GestosAviso(toast, handlers, {"wheelEndDelay": 40})

    ev1 = QWheelEvent(
        QPointF(50, 30),
        QPointF(70, 50),
        QPoint(0, -50),
        QPoint(0, 0),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    aplicacion_global.sendEvent(toast, ev1)

    ev2 = QWheelEvent(
        QPointF(50, 50),
        QPointF(70, 200),
        QPoint(0, -50),
        QPoint(0, 0),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    aplicacion_global.sendEvent(otro, ev2)

    QTest.qWait(90)
    assert any(e == ("move", -50.0) for e in eventos)
    assert any(e == ("move", -100.0) for e in eventos)
    assert eventos[-1] == ("dismiss", None)

    gestos.cleanup()
    padre.close()
    padre.deleteLater()

def test_eventos_mouse_reales_pasan_por_event_filter_sin_source_qt5(aplicacion_global) -> None:
    padre = QWidget()
    padre.resize(400, 300)
    toast = QWidget(padre)
    toast.setGeometry(20, 80, 300, 60)
    padre.show()

    handlers, eventos = _handlers_registro()
    gestos = GestosAviso(toast, handlers)

    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(50, 30),
        QPointF(70, 110),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    move = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(50, -30),
        QPointF(70, 50),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        QPointF(50, -30),
        QPointF(70, 50),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )

    aplicacion_global.sendEvent(toast, press)
    aplicacion_global.sendEvent(toast, move)
    aplicacion_global.sendEvent(toast, release)

    assert [e[0] for e in eventos] == ["start", "move", "dismiss"]
    assert eventos[1] == ("move", -60.0)

    gestos.cleanup()
    padre.close()
    padre.deleteLater()
