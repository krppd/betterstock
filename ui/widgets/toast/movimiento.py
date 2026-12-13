from __future__ import annotations

import math
import os
import time
import weakref
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QObject, QPoint, QTimer
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QWidget

_VALORES_REDUCIR = frozenset({"1", "true", "yes", "si", "sí", "on"})
_DECAY_RESORTE = 5.6

ESTADO_REPOSO: dict[str, float] = {
    "x": 0.0,
    "y": 0.0,
    "xPercent": 0.0,
    "yPercent": 0.0,
    "scale": 1.0,
    "opacity": 1.0,
    "blur": 0.0,
}

def prefers_reduced_motion(override: bool | None = None) -> bool:
    if override is not None:
        return bool(override)
    for nombre in ("BETTERSTOCK_REDUCE_MOTION", "REDUCE_MOTION"):
        valor = os.environ.get(nombre, "").strip().lower()
        if valor in _VALORES_REDUCIR:
            return True
    return False

def _clamp01(valor: float) -> float:
    if not math.isfinite(valor):
        return 0.0
    return min(1.0, max(0.0, float(valor)))

def _bezier_coord(t: float, p1: float, p2: float) -> float:
    inv = 1.0 - t
    return 3.0 * inv * inv * t * p1 + 3.0 * inv * t * t * p2 + t * t * t

def _bezier_deriv(t: float, p1: float, p2: float) -> float:
    inv = 1.0 - t
    return 3.0 * inv * inv * p1 + 6.0 * inv * t * (p2 - p1) + 3.0 * t * t * (1.0 - p2)

class Easing:

    @staticmethod
    def linear(t: float) -> float:
        return float(t)

    @staticmethod
    def easeIn(t: float) -> float:
        return t * t

    @staticmethod
    def easeOut(t: float) -> float:
        return 1.0 - (1.0 - t) * (1.0 - t)

    @staticmethod
    def easeInOut(t: float) -> float:
        return 2.0 * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 2) / 2.0

    @staticmethod
    def easeInCubic(t: float) -> float:
        return t * t * t

    @staticmethod
    def easeOutCubic(t: float) -> float:
        return 1.0 - (1.0 - t) ** 3

    ease_in = easeIn
    ease_out = easeOut
    ease_in_out = easeInOut
    ease_in_cubic = easeInCubic
    ease_out_cubic = easeOutCubic

    @staticmethod
    def bezier(x1: float, y1: float, x2: float, y2: float) -> Callable[[float], float]:
        cx1 = _clamp01(x1)
        cx2 = _clamp01(x2)

        def evaluar(progreso: float) -> float:
            x = _clamp01(progreso)
            if x <= 0.0 or x >= 1.0:
                return x

            t = x
            resuelto = False
            for _ in range(8):
                cx = _bezier_coord(t, cx1, cx2) - x
                d = _bezier_deriv(t, cx1, cx2)
                if abs(cx) < 1e-6:
                    resuelto = True
                    break
                if abs(d) < 1e-6:
                    break
                nt = t - cx / d
                if nt < 0.0 or nt > 1.0:
                    break
                t = nt

            if not resuelto:
                lo = 0.0
                hi = 1.0
                t = x
                for _ in range(16):
                    cx = _bezier_coord(t, cx1, cx2)
                    if abs(cx - x) < 1e-6:
                        break
                    if cx < x:
                        lo = t
                    else:
                        hi = t
                    t = (lo + hi) * 0.5

            return _bezier_coord(t, y1, y2)

        return evaluar

def spring_ease(damping_ratio: float, initial_velocity: float = 0.0) -> Callable[[float], float]:
    z = min(max(float(damping_ratio), 0.05), 0.999)
    wn = _DECAY_RESORTE / z
    wd = wn * math.sqrt(1.0 - z * z)
    b = (float(initial_velocity) - _DECAY_RESORTE) / wd

    def curva(t: float) -> float:
        if t >= 1.0:
            return 1.0
        return 1.0 + math.exp(-_DECAY_RESORTE * t) * (-math.cos(wd * t) + b * math.sin(wd * t))

    return curva

springEase = spring_ease

def spring(opts: Mapping[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
    entrada = dict(opts or {})
    entrada.update(kwargs)
    config: dict[str, Any] = {
        "type": "spring",
        "stiffness": 300.0,
        "damping": 30.0,
        "mass": 1.0,
        "velocity": 0.0,
        "rest_speed": 0.01,
        "rest_delta": 0.01,
    }
    if "restSpeed" in entrada and "rest_speed" not in entrada:
        entrada["rest_speed"] = entrada["restSpeed"]
    if "restDelta" in entrada and "rest_delta" not in entrada:
        entrada["rest_delta"] = entrada["restDelta"]
    config.update(entrada)
    return config

def easing(opts: Mapping[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
    entrada = dict(opts or {})
    entrada.update(kwargs)
    config: dict[str, Any] = {
        "type": "easing",
        "duration": 0.25,
        "ease": Easing.linear,
    }
    config.update(entrada)
    return config

def _signo(valor: float) -> float:
    if valor > 0:
        return 1.0
    if valor < 0:
        return -1.0
    return 0.0

class Channel:

    def __init__(self, valor: float) -> None:
        self.current = float(valor)
        self.origin = float(valor)
        self.target = float(valor)
        self.velocity = 0.0
        self.elapsed = 0.0
        self.config: dict[str, Any] | None = None
        self.active = False
        self.on_change: Callable[[float], None] | None = None
        self.on_settle: Callable[[], None] | None = None

    def set_target(self, target: float, config: Mapping[str, Any] | None = None) -> None:
        objetivo = float(target)
        if objetivo == self.current and (not config or not self.active):
            self.target = objetivo
            self.active = False
            return

        if not config:
            self.current = objetivo
            self.target = objetivo
            self.origin = objetivo
            self.velocity = 0.0
            self.elapsed = 0.0
            self.active = False
            if self.on_change is not None:
                self.on_change(self.current)
            return

        cfg = dict(config)
        if cfg.get("type") == "spring":
            v = float(cfg.get("velocity") or 0.0)
            if v:
                direccion = cfg.get("direction")
                signo = _signo(float(direccion)) if direccion is not None else _signo(objetivo - self.current)
                self.velocity = abs(v) * signo
            self.target = objetivo
            self.config = cfg
            self.active = True
            return

        self.origin = self.current
        self.target = objetivo
        self.velocity = 0.0
        self.elapsed = 0.0
        self.config = cfg
        self.active = self.target != self.current
        if not self.active:
            if self.on_change is not None:
                self.on_change(self.current)
            if self.on_settle is not None:
                self.on_settle()

    def step(self, dt_seconds: float) -> bool:
        if not self.active or self.config is None:
            return False
        c = self.config

        if c.get("type") == "spring":
            sub_dt = min(0.064, max(0.0, float(dt_seconds)))
            pasos = max(1, math.ceil(sub_dt / (1.0 / 60.0)))
            step_dt = sub_dt / pasos
            stiffness = float(c.get("stiffness", 300.0))
            damping = float(c.get("damping", 30.0))
            mass = max(1e-6, float(c.get("mass", 1.0)))
            rest_speed = float(c.get("rest_speed", c.get("restSpeed", 0.01)))
            rest_delta = float(c.get("rest_delta", c.get("restDelta", 0.01)))

            for _ in range(pasos):
                desplazamiento = self.current - self.target
                fuerza_resorte = -stiffness * desplazamiento
                fuerza_amort = -damping * self.velocity
                aceleracion = (fuerza_resorte + fuerza_amort) / mass
                self.velocity += aceleracion * step_dt
                self.current += self.velocity * step_dt

            if abs(self.velocity) <= rest_speed and abs(self.target - self.current) <= rest_delta:
                self.current = self.target
                self.velocity = 0.0
                self.active = False
                if self.on_change is not None:
                    self.on_change(self.current)
                if self.on_settle is not None:
                    self.on_settle()
                return True
        else:
            self.elapsed += max(0.0, float(dt_seconds))
            duracion_raw = float(c.get("duration", 0.25))
            duracion = duracion_raw if duracion_raw > 0.0 else 1e-6
            progreso = min(1.0, max(0.0, self.elapsed / duracion))
            curva = c.get("ease") or Easing.linear
            eased = float(curva(progreso))
            self.current = self.origin + (self.target - self.origin) * eased
            if progreso >= 1.0:
                self.current = self.target
                self.active = False
                if self.on_change is not None:
                    self.on_change(self.current)
                if self.on_settle is not None:
                    self.on_settle()
                return True

        if self.on_change is not None:
            self.on_change(self.current)
        return False

class MotionLoop:

    INTERVALO_MS = 16

    def __init__(self, reloj: Callable[[], float] | None = None) -> None:
        self.channels: set[Channel] = set()
        self._reloj = reloj or time.monotonic
        self.last_time = 0.0
        self._timer: QTimer | None = None
        self._activo = False

    def add(self, channel: Channel) -> None:
        self.channels.add(channel)
        self.kick()

    def remove(self, channel: Channel) -> None:
        self.channels.discard(channel)
        if not self.channels:
            self._detener_timer()

    def _asegurar_timer(self) -> QTimer | None:
        app = QCoreApplication.instance()
        if app is None:
            return None
        if self._timer is None or sip.isdeleted(self._timer):
            self._timer = QTimer(app)
            self._timer.setInterval(self.INTERVALO_MS)
            self._timer.timeout.connect(self._en_tick_timer)
        return self._timer

    def _detener_timer(self) -> None:
        self._activo = False
        if self._timer is not None and not sip.isdeleted(self._timer):
            try:
                self._timer.stop()
            except RuntimeError:
                pass

    def kick(self) -> None:
        if self._activo:
            return
        timer = self._asegurar_timer()
        if timer is None:
            return
        self.last_time = self._reloj()
        self._activo = True
        timer.start()

    def _en_tick_timer(self) -> None:
        self.tick(self._reloj())

    def tick(self, now: float | None = None) -> None:
        actual = self._reloj() if now is None else float(now)
        dt = min(0.1, max(0.0, actual - self.last_time))
        self.last_time = actual

        for channel in tuple(self.channels):
            channel.step(dt)
            if not channel.active:
                self.channels.discard(channel)

        if not self.channels:
            self._detener_timer()

motion_loop = MotionLoop()

class ControladorMovimiento:

    def __init__(
        self,
        initial: Mapping[str, float],
        on_change: Callable[[str, float], None] | None = None,
        on_settle: Callable[[str], None] | None = None,
        loop: MotionLoop | None = None,
    ) -> None:
        self.state: dict[str, float] = {k: float(v) for k, v in initial.items()}
        self._channels: dict[str, Channel] = {}
        self._loop = loop or motion_loop
        cb_change = on_change or (lambda _k, _v: None)
        cb_settle = on_settle or (lambda _k: None)

        for clave, valor in self.state.items():
            canal = Channel(valor)

            def _al_cambiar(v: float, k: str = clave) -> None:
                self.state[k] = v
                cb_change(k, v)

            def _al_asentar(k: str = clave) -> None:
                cb_settle(k)

            canal.on_change = _al_cambiar
            canal.on_settle = _al_asentar
            self._channels[clave] = canal

    def animate(
        self,
        targets: Mapping[str, float],
        transitions: Mapping[str, Any] | None = None,
    ) -> None:
        trans = transitions or {}
        defecto = trans.get("default")
        for clave, valor in targets.items():
            canal = self._channels.get(clave)
            if canal is None:
                continue
            canal.set_target(float(valor), trans.get(clave, defecto))
            if canal.active:
                self._loop.add(canal)

    def stop(self) -> None:
        for canal in self._channels.values():
            self._loop.remove(canal)
            canal.active = False

    def __getitem__(self, clave: str) -> Any:
        return getattr(self, clave)

def create_motion(
    initial: Mapping[str, float],
    on_change: Callable[[str, float], None] | None = None,
    on_settle: Callable[[str], None] | None = None,
    *,
    loop: MotionLoop | None = None,
) -> ControladorMovimiento:
    return ControladorMovimiento(initial, on_change=on_change, on_settle=on_settle, loop=loop)

@dataclass(slots=True)
class _GrupoAnimacion:
    restantes: int
    cancelado: bool = False
    al_terminar: Callable[[], None] | None = None

class ElementMotion:

    def __init__(self, widget: Any, *, reduced_motion: bool | None = None) -> None:
        self._widget_ref: weakref.ref[Any] = weakref.ref(widget)
        self._reduced_motion = reduced_motion
        self._grupos: dict[str, _GrupoAnimacion] = {}
        self._timers: dict[QTimer, tuple[_GrupoAnimacion, Mapping[str, float]]] = {}
        self._base_pos: QPoint | None = widget.pos() if isinstance(widget, QWidget) else None
        self._efecto_opacidad: QGraphicsOpacityEffect | None = None
        self.motion = create_motion(
            ESTADO_REPOSO,
            on_change=lambda _k, _v: self.render(),
            on_settle=self._asentar_clave,
        )

    @property
    def widget(self) -> Any:
        return self._widget_ref()

    @property
    def state(self) -> dict[str, float]:
        return self.motion.state

    def set_base_pos(self, pos: QPoint) -> None:
        self._base_pos = QPoint(pos)

    def set_reduced_motion(self, valor: bool | None) -> None:
        self._reduced_motion = valor
        if not (self._grupos or self._timers) or not prefers_reduced_motion(valor):
            return
        objetivos = {
            clave: canal.target
            for clave, canal in self.motion._channels.items() if canal.active
        }
        for grupo, props in self._timers.values():
            if not grupo.cancelado:
                objetivos.update(props)
        pendientes = tuple(self._grupos.items())
        self._detener()
        self.motion.animate(objetivos)
        for clave, grupo in pendientes:
            if self._grupos.get(clave) is grupo:
                self._asentar_clave(clave)

    def render(self) -> None:
        widget = self._widget_ref()
        if widget is None or (isinstance(widget, QObject) and sip.isdeleted(widget)):
            self.kill()
            return
        if hasattr(widget, "aplicar_transformacion"):
            widget.aplicar_transformacion(self.motion.state)
            return
        if not isinstance(widget, QWidget):
            return
        if self._base_pos is None:
            self._base_pos = widget.pos()
        st = self.motion.state
        dx = st["x"] + st["xPercent"] * widget.width() / 100.0
        dy = st["y"] + st["yPercent"] * widget.height() / 100.0
        widget.move(round(self._base_pos.x() + dx), round(self._base_pos.y() + dy))
        opacidad = min(1.0, max(0.0, st["opacity"]))
        if opacidad < 0.999 or self._efecto_opacidad is not None:
            if self._efecto_opacidad is None or sip.isdeleted(self._efecto_opacidad):
                self._efecto_opacidad = QGraphicsOpacityEffect(widget)
                widget.setGraphicsEffect(self._efecto_opacidad)
            self._efecto_opacidad.setOpacity(opacidad)

    def _asentar_clave(self, clave: str) -> None:
        grupo = self._grupos.pop(clave, None)
        if grupo is None:
            return
        grupo.restantes -= 1
        if grupo.restantes <= 0 and not grupo.cancelado and grupo.al_terminar is not None:
            grupo.al_terminar()

    def _reclamar(
        self,
        claves: list[str],
        al_terminar: Callable[[], None] | None,
    ) -> _GrupoAnimacion:
        grupo = _GrupoAnimacion(restantes=len(claves), al_terminar=al_terminar)
        for clave in claves:
            previo = self._grupos.get(clave)
            if previo is not None:
                previo.cancelado = True
            self._grupos[clave] = grupo
        return grupo

    def set(self, props: Mapping[str, float]) -> ElementMotion:
        for clave in props:
            previo = self._grupos.pop(clave, None)
            if previo is not None:
                previo.cancelado = True
        self.motion.animate(props)
        self.render()
        return self

    def to(
        self,
        props: Mapping[str, float],
        options: Mapping[str, Any] | None = None,
        *,
        duration: float | None = None,
        ease: Callable[[float], float] | None = None,
        spring: Mapping[str, Any] | None = None,
        delay: float | None = None,
        on_complete: Callable[[], None] | None = None,
    ) -> ElementMotion:
        opts = dict(options or {})
        dur = float(duration if duration is not None else opts.get("duration", 0.3))
        curva = ease if ease is not None else opts.get("ease")
        resorte = spring if spring is not None else opts.get("spring")
        retardo = float(delay if delay is not None else opts.get("delay", 0.0))
        callback = on_complete if on_complete is not None else opts.get("on_complete", opts.get("onComplete"))

        claves = list(props.keys())
        if not claves:
            if callback is not None:
                callback()
            return self

        reducido = prefers_reduced_motion(self._reduced_motion)
        if reducido or (not resorte and dur <= 0.0):
            self.set(props)
            if callback is not None:
                callback()
            return self

        grupo = self._reclamar(claves, callback)
        crear_resorte = globals()["spring"]
        transicion = (
            crear_resorte(resorte)
            if resorte
            else easing({"duration": dur, "ease": curva or Easing.linear})
        )
        transiciones = {clave: transicion for clave in claves}

        def arrancar() -> None:
            if grupo.cancelado:
                return
            self.motion.animate(props, transiciones)
            for clave in claves:
                canal = self.motion._channels.get(clave)
                if canal is not None and not canal.active and self._grupos.get(clave) is grupo:
                    self._asentar_clave(clave)

        if retardo > 0.0 and QCoreApplication.instance() is not None:
            parent_obj = self.widget if isinstance(self.widget, QObject) and not sip.isdeleted(self.widget) else None
            timer = QTimer(parent_obj)
            timer.setSingleShot(True)

            def _disparar() -> None:
                self._timers.pop(timer, None)
                if not sip.isdeleted(timer):
                    timer.deleteLater()
                arrancar()

            timer.timeout.connect(_disparar)
            self._timers[timer] = (grupo, props)
            timer.start(max(1, round(retardo * 1000.0)))
        else:
            arrancar()

        return self

    def get(self, key: str) -> float:
        return self.motion.state[key]

    def _detener(self) -> None:
        self.motion.stop()
        for timer in tuple(self._timers):
            if not sip.isdeleted(timer):
                timer.stop()
                timer.deleteLater()
        self._timers.clear()

    def kill(self) -> ElementMotion:
        self._detener()
        for grupo in self._grupos.values():
            grupo.cancelado = True
        self._grupos.clear()
        return self

_controladores: dict[int, tuple[weakref.ref[Any], ElementMotion]] = {}

def _limpiar_controlador(widget_id: int) -> None:
    par = _controladores.pop(widget_id, None)
    if par is not None:
        par[1].kill()

def motion_of(widget: Any, *, reduced_motion: bool | None = None) -> ElementMotion:
    wid = id(widget)
    par = _controladores.get(wid)
    ctrl = par[1] if par is not None and par[0]() is widget else None
    if par is not None and ctrl is None:
        _limpiar_controlador(wid)
    if ctrl is None:
        ctrl = ElementMotion(widget, reduced_motion=reduced_motion)
        ref = weakref.ref(widget, lambda _r, key=wid: _limpiar_controlador(key))
        _controladores[wid] = (ref, ctrl)
        if isinstance(widget, QObject) and not sip.isdeleted(widget):
            def _en_destruccion(_obj: Any = None, *, key: int = wid) -> None:
                _limpiar_controlador(key)

            widget.destroyed.connect(_en_destruccion)
    elif reduced_motion is not None:
        ctrl.set_reduced_motion(reduced_motion)
    return ctrl

def kill_motion(widget: Any) -> None:
    par = _controladores.get(id(widget))
    if par is not None and par[0]() is widget:
        par[1].kill()

def liberar_motion(widget: Any) -> None:
    wid = id(widget)
    par = _controladores.get(wid)
    if par is not None and par[0]() is widget:
        _limpiar_controlador(wid)

__all__ = [
    "ESTADO_REPOSO",
    "Channel",
    "ControladorMovimiento",
    "Easing",
    "ElementMotion",
    "MotionLoop",
    "create_motion",
    "easing",
    "kill_motion",
    "liberar_motion",
    "motion_loop",
    "motion_of",
    "prefers_reduced_motion",
    "spring",
    "springEase",
    "spring_ease",
]
