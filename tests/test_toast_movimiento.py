from __future__ import annotations

import math

from PyQt6.QtWidgets import QWidget

from ui.widgets.toast.movimiento import (
    Channel,
    Easing,
    MotionLoop,
    create_motion,
    easing,
    kill_motion,
    motion_of,
    prefers_reduced_motion,
    spring,
    spring_ease,
)

def test_spring_settles_with_overshoot_and_substepping() -> None:
    cambios: list[float] = []
    asentado: list[bool] = []
    canal = Channel(0.0)
    canal.on_change = cambios.append
    canal.on_settle = lambda: asentado.append(True)
    canal.set_target(100.0, spring({"stiffness": 144, "damping": 14}))

    for _ in range(200):
        if canal.step(1.0 / 60.0):
            break

    assert canal.active is False
    assert canal.current == 100.0
    assert canal.velocity == 0.0
    assert asentado == [True]
    assert max(cambios) > 100.0

def test_spring_retargeting_keeps_velocity() -> None:
    canal = Channel(0.0)
    canal.set_target(100.0, spring({"stiffness": 300, "damping": 20}))
    for _ in range(5):
        canal.step(1.0 / 60.0)
    velocidad_en_vuelo = canal.velocity
    assert velocidad_en_vuelo > 0.0

    canal.set_target(20.0, spring({"stiffness": 300, "damping": 20, "velocity": 0}))
    assert canal.velocity == velocidad_en_vuelo

def test_spring_kick_usa_direction_explicita() -> None:
    canal = Channel(0.0)
    canal.set_target(0.0, spring({"stiffness": 144, "damping": 14, "velocity": 2400, "direction": -1}))
    canal2 = Channel(50.0)
    canal2.set_target(0.0, spring({"stiffness": 144, "damping": 14, "velocity": 2400, "direction": 1}))
    assert canal2.velocity == 2400.0

def test_motion_loop_clamps_dt_to_0_1_seconds() -> None:
    tiempo = [10.0]
    loop = MotionLoop(reloj=lambda: tiempo[0])
    canal = Channel(0.0)
    canal.set_target(100.0, easing({"duration": 1.0, "ease": Easing.linear}))
    loop.channels.add(canal)
    loop.last_time = 10.0

    loop.tick(15.0)
    assert math.isclose(canal.current, 10.0, rel_tol=1e-6)

def test_easing_bezier_y_curvas_clasicas() -> None:
    curva = Easing.bezier(0.8, 0.3, 0.5, 0.8)
    assert curva(0.0) == 0.0
    assert curva(1.0) == 1.0
    medio = curva(0.5)
    assert 0.0 < medio < 1.0
    assert math.isclose(Easing.easeOutCubic(0.0), 0.0)
    assert math.isclose(Easing.easeOutCubic(1.0), 1.0)
    assert Easing.easeOutCubic(0.5) > 0.5

def test_spring_ease_llega_a_1_y_sobresale_con_bajo_damping() -> None:
    curva = spring_ease(0.55)
    assert math.isclose(curva(0.0), 0.0, abs_tol=1e-9)
    assert curva(1.0) == 1.0
    muestras = [curva(i / 40.0) for i in range(41)]
    assert max(muestras) > 1.05

def test_create_motion_anima_y_detiene() -> None:
    loop = MotionLoop(reloj=lambda: 0.0)
    cambios: list[tuple[str, float]] = []
    asentados: list[str] = []
    m = create_motion(
        {"x": 0.0, "opacity": 0.0},
        on_change=lambda k, v: cambios.append((k, v)),
        on_settle=asentados.append,
        loop=loop,
    )
    m.animate({"x": 40.0, "opacity": 1.0}, {"default": easing({"duration": 0.2})})
    loop.last_time = 0.0
    loop.tick(0.1)
    assert math.isclose(m.state["x"], 20.0, rel_tol=1e-5)
    loop.tick(0.2)
    assert math.isclose(m.state["opacity"], 1.0, rel_tol=1e-6)
    assert set(asentados) == {"x", "opacity"}

    m.animate({"x": 0.0}, {"x": easing({"duration": 0.5})})
    m.stop()
    assert not any(c.active for c in m._channels.values())

def test_element_motion_y_reduced_motion(aplicacion_global, monkeypatch) -> None:
    widget = QWidget()
    widget.resize(200, 50)
    m = motion_of(widget)
    m.set({"y": 10.0, "opacity": 0.5})
    assert m.get("y") == 10.0
    assert m.get("opacity") == 0.5

    completado: list[bool] = []
    monkeypatch.setenv("BETTERSTOCK_REDUCE_MOTION", "1")
    assert prefers_reduced_motion() is True
    m.to({"y": 80.0, "opacity": 1.0}, {"duration": 0.5, "on_complete": lambda: completado.append(True)})
    assert m.get("y") == 80.0
    assert m.get("opacity") == 1.0
    assert completado == [True]

    monkeypatch.delenv("BETTERSTOCK_REDUCE_MOTION")
    assert prefers_reduced_motion() is False

    completado2: list[bool] = []
    m.to({"y": 80.0}, {"duration": 0.2, "on_complete": lambda: completado2.append(True)})
    assert completado2 == [True]

    kill_motion(widget)
    widget.deleteLater()


def test_reducir_movimiento_completa_solo_transiciones_vigentes(aplicacion_global):
    from PyQt6.QtTest import QTest

    widget = QWidget()
    ctrl = motion_of(widget, reduced_motion=False)
    completadas = []
    ctrl.to({"x": 10}, delay=0.03, on_complete=lambda: completadas.append("cancelada"))
    ctrl.to({"x": 90, "y": 45}, delay=0.03, on_complete=lambda: completadas.append("demorada"))
    ctrl.to({"opacity": 0.5}, duration=1, on_complete=lambda: completadas.append("activa"))
    assert ctrl.motion._channels["opacity"].active
    assert ctrl._timers

    ctrl.set_reduced_motion(True)
    assert ctrl.get("x") == 90 and ctrl.get("y") == 45
    assert ctrl.get("opacity") == 0.5
    assert not ctrl._timers
    assert not any(canal.active for canal in ctrl.motion._channels.values())
    assert sorted(completadas) == ["activa", "demorada"]
    ctrl.set_reduced_motion(False)
    QTest.qWait(60)
    assert sorted(completadas) == ["activa", "demorada"]
    assert not any(canal.active for canal in ctrl.motion._channels.values())
    ctrl.to({"x": 120}, duration=1)
    assert ctrl.motion._channels["x"].active
    ctrl.kill()
    widget.deleteLater()
