from __future__ import annotations

import weakref
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, QTimer, Qt
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import QLabel, QWidget
from qfluentwidgets import qconfig

from ui.widgets.toast.aviso import MARGEN_SOMBRA, Aviso
from ui.widgets.toast.cola import (
    ICONO_AUTO,
    TOAST_POSITIONS,
    ColaAvisos,
    Fila,
    ItemAviso,
)
from ui.widgets.toast.contenido import ContenidoAviso, escala_aviso
from ui.widgets.toast.gestos import GESTOS_DEFECTO, attach_gestures
from ui.widgets.toast.morph import (
    MORPH_DEFECTO,
    ControlMorph,
    finalizar_restauracion,
    morph_desde_origen,
)
from ui.widgets.toast.movimiento import (
    Easing,
    kill_motion,
    motion_of,
    prefers_reduced_motion,
    spring_ease,
)
from ui.widgets.toast.pila import (
    STACK_DEFAULTS,
    calcular_pila,
    stack_direction,
)
from ui.widgets.toast.temporizadores import Temporizadores

HOST_DEFAULTS: dict[str, Any] = {
    "relayoutDuration": 0.6,
    "expandDuration": 0.55,
    "expandDamping": 0.55,
    "expandStagger": 0.06,
    "enterDuration": 0.22,
    "enterDistance": 12,
    "enterBlur": 6,
    "exitDuration": 0.3,
    "exitDistance": 24,
    "exitBlur": 4,
    "collapseDelay": 150,
    "fadeDistance": 120,
    "stack": STACK_DEFAULTS,
    "gestures": GESTOS_DEFECTO,
    "morph": MORPH_DEFECTO,
}
HOST_DEFECTO = HOST_DEFAULTS

class HostAvisos(QObject):

    DURACION_MS = 4000
    MAXIMO = 5
    POSICION = "top-center"
    MARGEN = 12
    ANCHO_MIN = 320
    ANCHO_MAX = 460
    ANCHO_BASE = 380
    ANCHO_CONTENIDO = 440

    def __init__(
        self,
        padre: QWidget,
        *,
        cola: ColaAvisos | None = None,
        options: Mapping[str, Any] | None = None,
        reduced_motion: bool = False,
    ) -> None:
        super().__init__(padre)
        self._padre_ref: weakref.ref[QWidget] | None = weakref.ref(padre)
        self._config: dict[str, Any] = {**HOST_DEFAULTS, **dict(options or {})}
        self._stack_options: dict[str, Any] = {
            **STACK_DEFAULTS,
            **dict(self._config.get("stack") or {}),
        }
        self._gesture_options: dict[str, Any] = {
            **GESTOS_DEFECTO,
            **dict(self._config.get("gestures") or {}),
        }
        self._morph_options: dict[str, Any] = {
            **MORPH_DEFECTO,
            **dict(self._config.get("morph") or {}),
        }
        self._reduced_motion = bool(reduced_motion)

        if cola is None:
            self._cola = ColaAvisos()
            self._cola.configurar(
                {
                    "position": self.POSICION,
                    "duration": self.DURACION_MS,
                    "max": self.MAXIMO,
                }
            )
        else:
            self._cola = cola

        self._relayout_ease = Easing.easeOutCubic
        self._expand_ease = spring_ease(float(self._config["expandDamping"]))
        self._enter_ease = Easing.easeOutCubic

        ref_host = weakref.ref(self)

        def _en_expirar(tid: int) -> None:
            inst = ref_host()
            if inst is not None and not sip.isdeleted(inst):
                inst._al_expirar(tid)

        self._timers = Temporizadores(_en_expirar, self)
        self._avisos: dict[int, Aviso] = {}
        self._reinicios: dict[int, int] = {}
        self._detachers: dict[int, Callable[[], None]] = {}
        self._expanded: set[str] = set()
        self._collapse_timers: dict[str, QTimer] = {}
        self._morphing: set[int] = set()
        self._morph_controllers: dict[int, ControlMorph] = {}
        self._dragging: set[int] = set()
        self._saliendo: set[int] = set()
        self._destruido = False

        anunciador_amable = QLabel("", padre)
        anunciador_asertivo = QLabel("", padre)
        for anunciador, nombre in (
            (anunciador_amable, "Avisos"),
            (anunciador_asertivo, "Alertas"),
        ):
            anunciador.setObjectName(f"sbt-announcer-{nombre.lower()}")
            anunciador.setAccessibleName(nombre)
            anunciador.setWordWrap(True)
            anunciador.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            anunciador.setGeometry(-9999, -9999, 1, 1)
            anunciador.show()
        self._anunciador_amable_ref: weakref.ref[QLabel] = weakref.ref(anunciador_amable)
        self._anunciador_asertivo_ref: weakref.ref[QLabel] = weakref.ref(anunciador_asertivo)

        def _en_cambio_cola(items: list[ItemAviso]) -> None:
            inst = ref_host()
            if inst is not None and not sip.isdeleted(inst):
                inst._sincronizar(items)

        self._cancelar_suscripcion = self._cola.suscribir(_en_cambio_cola)
        padre.installEventFilter(self)

        def _en_destruccion(_obj: Any = None) -> None:
            inst = ref_host()
            if inst is not None and not sip.isdeleted(inst):
                inst._al_destruir_padre()

        padre.destroyed.connect(_en_destruccion)
        self._conectado_tema = False
        self._slot_tema: Callable[..., None] | None = None
        if hasattr(qconfig, "themeChanged"):

            def _en_cambio_tema(*args: Any) -> None:
                inst = ref_host()
                if inst is None or sip.isdeleted(inst):
                    try:
                        qconfig.themeChanged.disconnect(_en_cambio_tema)
                    except (TypeError, RuntimeError):
                        pass
                    return
                inst._al_cambiar_tema(*args)

            self._slot_tema = _en_cambio_tema
            qconfig.themeChanged.connect(_en_cambio_tema)
            self._conectado_tema = True

    @property
    def _padre(self) -> QWidget | None:
        return self._padre_ref() if self._padre_ref is not None else None

    @property
    def _anunciador_amable(self) -> QLabel | None:
        return self._anunciador_amable_ref()

    @property
    def _anunciador_asertivo(self) -> QLabel | None:
        return self._anunciador_asertivo_ref()

    @property
    def reduced_motion(self) -> bool:
        return self._reduced_motion

    @reduced_motion.setter
    def reduced_motion(self, valor: bool) -> None:
        self._reduced_motion = bool(valor)
        if self._reduced_motion:
            for ctrl in tuple(self._morph_controllers.values()):
                ctrl.settle()
            for item in self._cola.items:
                if isinstance(item.origen, QWidget):
                    finalizar_restauracion(item.origen)
        for aviso in tuple(self._avisos.values()):
            if sip.isdeleted(aviso):
                continue
            aviso.set_reduced_motion(self._override_motion())
            motion_of(aviso).set_reduced_motion(self._override_motion())

    def _override_motion(self) -> bool | None:
        return True if self._reduced_motion else None

    def _es_reduced_motion(self) -> bool:
        return self._reduced_motion or prefers_reduced_motion()

    @property
    def cola(self) -> ColaAvisos:
        return self._cola

    @property
    def avisos(self) -> list[Aviso]:
        return list(self._avisos.values())

    def isExpanded(self, posicion: str) -> bool:
        return posicion in self._expanded

    esta_expandida = isExpanded

    def mostrar(
        self,
        mensaje: str = "",
        *,
        titulo: str | None = None,
        tipo: str = "info",
        duracion: int | None = None,
        key: str | None = None,
        contenido: QWidget | None = None,
        filas: Sequence[Fila] | None = None,
        intro: str = "",
        posicion: str | None = None,
        closable: bool | None = None,
        origen: QWidget | None = None,
        estilo_origen: Mapping[str, Any] | None = None,
        tint: Mapping[str, str] | None = None,
        icono: Any = ICONO_AUTO,
        component: Any = None,
        props: Mapping[str, Any] | None = None,
    ) -> int:
        if filas is not None:
            contenido = ContenidoAviso(intro, filas)
        datos: dict[str, Any] = {
            "mensaje": mensaje,
            "titulo": titulo,
            "tipo": tipo,
            "duracion": duracion,
            "key": key,
            "contenido": contenido,
            "closable": closable,
            "origen": origen,
            "estilo_origen": estilo_origen,
            "tint": tint,
            "component": component,
            "props": dict(props or {}),
        }
        if posicion is not None:
            datos["posicion"] = posicion
        if icono is not ICONO_AUTO:
            datos["icono"] = icono
        return self._cola.mostrar(datos)

    def descartar(self, id: int) -> None:
        self._cola.descartar(id)

    def descartar_todos(self) -> None:
        self._cola.descartar_todos()

    def configurar(self, patch: Mapping[str, Any]) -> None:
        self._cola.configurar(patch)

    def pause(self, id: int) -> None:
        self._timers.pausar(id)

    def resume(self, id: int) -> None:
        self._timers.reanudar(id)

    def itemsAt(self, posicion: str) -> list[ItemAviso]:
        return [
            item
            for item in reversed(self._cola.items)
            if not item.closing and item.posicion == posicion
        ]

    items_en = itemsAt

    def _posicion_de(self, id: int) -> str | None:
        item = self._cola.obtener(id)
        if item is not None and item.posicion in TOAST_POSITIONS:
            return item.posicion
        return None

    def _margen(self) -> int:
        return round(self.MARGEN * escala_aviso())

    def _ancho(self, item: ItemAviso) -> int:
        escala = escala_aviso()
        base = (
            self.ANCHO_CONTENIDO
            if (item.contenido is not None or item.component is not None)
            else self.ANCHO_BASE
        )
        ancho = round(base * escala)
        if isinstance(item.contenido, ContenidoAviso):
            externos = 2 * MARGEN_SOMBRA + 2 * round(16 * escala)
            if item.icono:
                externos += max(18, round(20 * escala)) + round(10 * escala)
            if item.closable:
                externos += max(24, round(24 * escala)) + round(10 * escala)
            ancho = max(ancho, item.contenido.ancho_filas() + externos)
        minimo = round(self.ANCHO_MIN * escala)
        maximo = round(self.ANCHO_MAX * escala)
        ancho = max(minimo, min(maximo, ancho))
        if self._padre is not None:
            disponible = self._padre.width() - 2 * self._margen()
            ancho = min(ancho, max(120, disponible))
        return ancho

    def _destino_base(self, posicion: str, aviso: Aviso) -> QPoint:
        assert self._padre is not None
        pw = self._padre.width()
        ph = self._padre.height()
        aw = aviso.width()
        ah = aviso.height()

        if posicion.endswith("left"):
            x = self._margen()
        elif posicion.endswith("right"):
            x = max(self._margen(), pw - aw - self._margen())
        else:
            x = max(self._margen(), (pw - aw) // 2)

        if posicion.startswith("bottom"):
            y = ph - ah - self._margen()
        elif posicion.startswith("center"):
            y = ph // 2
        else:
            y = self._margen()
        return QPoint(x, y)

    def _contenido_de_item(self, item: ItemAviso) -> QWidget | None:
        if item.contenido is not None:
            return item.contenido
        if item.component is not None:
            comp = item.component
            if isinstance(comp, QWidget):
                return comp
            if callable(comp):
                widget = comp(**item.props)
                for senal in ("cerrar", "closed", "closeRequested"):
                    sig = getattr(widget, senal, None)
                    if sig is not None and hasattr(sig, "connect"):
                        sig.connect(lambda *_a, tid=item.id: self._cola.descartar(tid))
                return widget
        return None

    def _datos(self, item: ItemAviso) -> dict[str, Any]:
        return {
            "mensaje": item.mensaje,
            "titulo": item.titulo,
            "tipo": item.tipo,
            "icono": item.icono,
            "tint": item.tint,
            "closable": item.closable,
            "contenido": self._contenido_de_item(item),
        }

    def _anunciar(self, item: ItemAviso | None) -> None:
        if item is None or self._destruido or self._padre is None:
            return
        texto = " — ".join(p for p in (item.titulo, item.mensaje) if p).strip()
        if not texto:
            return
        objetivo = (
            self._anunciador_asertivo
            if item.tipo == "error"
            else self._anunciador_amable
        )
        if objetivo is None or sip.isdeleted(objetivo):
            return
        objetivo.setText("")
        objetivo.setAccessibleDescription("")
        QTimer.singleShot(
            0,
            lambda obj=objetivo, txt=texto: (
                obj.setText(txt),
                obj.setAccessibleDescription(txt),
            )
            if not sip.isdeleted(obj)
            else None,
        )

    def _reordenar_z(self) -> None:
        pares = [
            (aviso.z_index, item_id, aviso)
            for item_id, aviso in self._avisos.items()
            if not sip.isdeleted(aviso) and aviso.isVisible()
        ]
        pares.sort(key=lambda par: (par[0], par[1]))
        for _, _, aviso in pares:
            aviso.raise_()

    def relayout(
        self,
        posicion: str,
        *,
        instant_id: int | None = None,
        instant: bool = False,
        duration: float | None = None,
        ease: Callable[[float], float] | None = None,
        stagger: float = 0.0,
    ) -> None:
        if self._destruido or self._padre is None:
            return
        items = self.itemsAt(posicion)
        if not items:
            return

        alturas: list[int] = []
        for item in items:
            av = self._avisos.get(item.id)
            if av is not None and not sip.isdeleted(av):
                ancho = self._ancho(item)
                if av.width() != ancho:
                    av.setFixedWidth(ancho)
                    av.ajustar_tamano()
                elif isinstance(item.contenido, ContenidoAviso):
                    av.ajustar_tamano()
                alturas.append(av.height())
            else:
                alturas.append(0)

        slots = calcular_pila(
            len(items),
            posicion=posicion,
            expandido=posicion in self._expanded,
            alturas=alturas,
            opciones=self._stack_options,
        )
        reducido = self._es_reduced_motion()
        dur = float(duration if duration is not None else self._config["relayoutDuration"])
        curva = ease or self._relayout_ease

        for rank, item in enumerate(items):
            aviso = self._avisos.get(item.id)
            slot = slots[rank]
            if aviso is None or sip.isdeleted(aviso):
                continue

            aviso.z_index = slot.z_index
            aviso.set_posicion(posicion)
            aviso.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not slot.visible)
            aviso.setProperty("ariaHidden", not slot.visible)
            if not slot.visible:
                aviso.setAccessibleName("")
            else:
                aviso.setAccessibleName(str(item.titulo or item.mensaje or ""))

            base = self._destino_base(posicion, aviso)
            aviso.set_base_pos(base)
            motion = motion_of(aviso, reduced_motion=self._override_motion())
            motion.set_base_pos(base)

            target = {
                "x": 0.0,
                "y": float(slot.y),
                "scale": float(slot.scale),
                "opacity": float(slot.opacity),
            }
            if item.id in self._dragging:
                motion.set({"x": 0.0, "scale": float(slot.scale)})
                continue
            if instant or item.id == instant_id or reducido or dur <= 0.0:
                motion.set(target)
                continue

            motion.to(
                target,
                {
                    "duration": dur,
                    "ease": curva,
                    "delay": float(stagger) * rank,
                },
            )

        self._reordenar_z()

    def slotYOf(self, id: int) -> float:
        posicion = self._posicion_de(id)
        if not posicion:
            return 0.0
        items = self.itemsAt(posicion)
        rank = next((idx for idx, it in enumerate(items) if it.id == id), -1)
        if rank < 0:
            return 0.0
        alturas = [
            self._avisos[it.id].height() if it.id in self._avisos else 0
            for it in items
        ]
        slots = calcular_pila(
            len(items),
            posicion=posicion,
            expandido=posicion in self._expanded,
            alturas=alturas,
            opciones=self._stack_options,
        )
        return float(slots[rank].y) if rank < len(slots) else 0.0

    def _is_busy(self, posicion: str) -> bool:
        return any(item.id in self._morphing for item in self.itemsAt(posicion))

    def expand(self, posicion: str) -> None:
        if posicion in self._expanded:
            return
        self._expanded.add(posicion)
        for item in self.itemsAt(posicion):
            self._timers.pausar(item.id)
        self.relayout(
            posicion,
            duration=float(self._config["expandDuration"]),
            ease=self._expand_ease,
            stagger=float(self._config["expandStagger"]),
        )

    def collapse(self, posicion: str) -> None:
        if posicion not in self._expanded:
            return
        self._expanded.discard(posicion)
        for item in self.itemsAt(posicion):
            self._timers.reanudar(item.id)
        self.relayout(
            posicion,
            duration=float(self._config["expandDuration"]),
            ease=self._expand_ease,
            stagger=float(self._config["expandStagger"]),
        )

    def toggle(self, posicion: str) -> None:
        if posicion in self._expanded:
            self.collapse(posicion)
        else:
            self.expand(posicion)

    def _cancelar_collapse_timer(self, posicion: str) -> None:
        timer = self._collapse_timers.pop(posicion, None)
        if timer is not None and not sip.isdeleted(timer):
            timer.stop()
            timer.deleteLater()

    def onPointerEnter(self, posicion: str, id: int) -> None:
        if self._is_busy(posicion):
            return
        self._cancelar_collapse_timer(posicion)
        self._timers.pausar(id)
        self.expand(posicion)

    def onPointerLeave(self, posicion: str, id: int) -> None:
        if id in self._morphing:
            return
        self._cancelar_collapse_timer(posicion)
        pos_actual = self._posicion_de(id) or posicion
        if not self.itemsAt(pos_actual):
            return
        delay = max(1, int(self._config["collapseDelay"]))
        timer = QTimer(self)
        timer.setSingleShot(True)

        def _al_vencer() -> None:
            self._collapse_timers.pop(pos_actual, None)
            if not sip.isdeleted(timer):
                timer.deleteLater()
            if not self._destruido:
                self.collapse(pos_actual)
                if pos_actual not in self._expanded:
                    item = self._cola.obtener(id)
                    if item is not None and not item.closing:
                        self._timers.reanudar(id)

        timer.timeout.connect(_al_vencer)
        self._collapse_timers[pos_actual] = timer
        timer.start(delay)

    def _after_settle(self, posicion: str) -> None:
        if self._is_busy(posicion) or self._destruido:
            return
        pos_cursor = QCursor.pos()
        for item in self.itemsAt(posicion):
            av = self._avisos.get(item.id)
            if av is None or sip.isdeleted(av) or not av.isVisible():
                continue
            local = av.mapFromGlobal(pos_cursor)
            if av.underMouse() or av.rect().contains(local):
                self.expand(posicion)
                return

    def bind(self, aviso: Aviso | None, id: int) -> None:
        if aviso is None:
            self.unbind(id)
            return
        self.unbind(id)
        self._avisos[id] = aviso
        aviso.set_reduced_motion(self._override_motion())

        posicion = self._posicion_de(id) or self.POSICION
        ref_host = weakref.ref(self)
        ref_aviso = weakref.ref(aviso)

        def _al_entrar() -> None:
            inst = ref_host()
            if inst is not None and not sip.isdeleted(inst):
                inst.onPointerEnter(inst._posicion_de(id) or posicion, id)

        def _al_salir() -> None:
            inst = ref_host()
            if inst is not None and not sip.isdeleted(inst):
                inst.onPointerLeave(inst._posicion_de(id) or posicion, id)

        def _al_cerrar() -> None:
            inst = ref_host()
            if inst is not None and not sip.isdeleted(inst):
                inst._cola.descartar(id)

        aviso.al_entrar = _al_entrar
        aviso.al_salir = _al_salir
        aviso.al_cerrar = _al_cerrar

        fade_distance = float(self._config["fadeDistance"])

        def _is_locked() -> bool:
            inst = ref_host()
            return False if inst is None else (id in inst._morphing or id in inst._saliendo)

        def _on_start() -> None:
            inst = ref_host()
            av = ref_aviso()
            if inst is None or av is None:
                return
            inst._dragging.add(id)
            motion_of(av, reduced_motion=inst._override_motion()).kill()
            inst._timers.pausar(id)

        def _on_move(offset: float) -> None:
            inst = ref_host()
            av = ref_aviso()
            if inst is None or av is None:
                return
            base = inst.slotYOf(id)
            op = max(0.0, 1.0 + min(0.0, offset) / max(1.0, fade_distance))
            motion_of(av, reduced_motion=inst._override_motion()).set(
                {"y": base + offset, "opacity": op}
            )

        def _on_cancel() -> None:
            inst = ref_host()
            av = ref_aviso()
            if inst is None or av is None:
                return
            inst._dragging.discard(id)
            motion_of(av, reduced_motion=inst._override_motion()).to(
                {"y": inst.slotYOf(id), "opacity": 1.0},
                {"duration": 0.25, "ease": Easing.easeOutCubic},
            )
            pos = inst._posicion_de(id)
            if pos not in inst._expanded:
                inst._timers.reanudar(id)

        def _on_dismiss() -> None:
            inst = ref_host()
            if inst is None:
                return
            inst._dragging.discard(id)
            inst._cola.descartar(id)

        def _on_toggle_expand() -> None:
            inst = ref_host()
            av = ref_aviso()
            if inst is None or av is None:
                return
            inst._dragging.discard(id)
            motion_of(av, reduced_motion=inst._override_motion()).to(
                {"y": inst.slotYOf(id), "opacity": 1.0},
                {"duration": 0.25, "ease": Easing.easeOutCubic},
            )
            pos = inst._posicion_de(id)
            if pos:
                inst.toggle(pos)

        detach = attach_gestures(
            aviso,
            {
                "is_locked": _is_locked,
                "on_start": _on_start,
                "on_move": _on_move,
                "on_cancel": _on_cancel,
                "on_dismiss": _on_dismiss,
                "on_toggle_expand": _on_toggle_expand,
            },
            self._gesture_options,
        )
        self._detachers[id] = detach

    def unbind(self, id: int) -> None:
        detach = self._detachers.pop(id, None)
        if detach is not None:
            detach()
        self._dragging.discard(id)

    def enter(
        self,
        aviso: Aviso,
        id: int,
        done: Callable[[], None] | None = None,
    ) -> None:
        item = self._cola.obtener(id)
        posicion = item.posicion if item is not None else self.POSICION
        self._avisos[id] = aviso

        if item is not None and item.duracion > 0:
            self._timers.iniciar(id, item.duracion)
        if posicion in self._expanded:
            self._timers.pausar(id)

        self.relayout(posicion, instant_id=id)
        aviso.show()
        self._reordenar_z()
        self._anunciar(item)

        origen = item.origen if item is not None else None
        puede_morph = (
            isinstance(origen, QWidget)
            and not sip.isdeleted(origen)
            and origen.isVisible()
            and not self._es_reduced_motion()
        )
        if not puede_morph:
            self._slide_in(aviso, posicion, done)
            return

        self._morphing.add(id)

        def _termino_morph() -> None:
            self._morphing.discard(id)
            self._morph_controllers.pop(id, None)
            self._after_settle(posicion)
            if done is not None:
                done()

        ctrl = morph_desde_origen(
            aviso=aviso,
            origin=origen,
            origin_style=item.estilo_origen if item is not None else None,
            options=self._morph_options,
            on_settle=_termino_morph,
        )
        if ctrl is None:
            self._morphing.discard(id)
            self._slide_in(aviso, posicion, done)
            return
        self._morph_controllers[id] = ctrl

    def _slide_in(
        self,
        aviso: Aviso,
        posicion: str,
        done: Callable[[], None] | None,
    ) -> None:
        direccion = stack_direction(posicion)
        motion = motion_of(aviso, reduced_motion=self._override_motion())
        rest_y = motion.get("y")
        if self._es_reduced_motion():
            motion.set({"x": 0.0, "y": rest_y, "opacity": 1.0, "blur": 0.0})
            if done is not None:
                done()
            return

        motion.set(
            {
                "x": 0.0,
                "y": rest_y - float(self._config["enterDistance"]) * direccion,
                "opacity": 0.0,
                "blur": float(self._config["enterBlur"]),
            }
        )
        motion.to(
            {"y": rest_y, "opacity": 1.0, "blur": 0.0},
            {
                "duration": float(self._config["enterDuration"]),
                "ease": self._enter_ease,
                "on_complete": done,
            },
        )

    def leave(
        self,
        aviso: Aviso,
        id: int,
        done: Callable[[], None] | None = None,
    ) -> None:
        if id in self._saliendo:
            return
        self._saliendo.add(id)

        ctrl = self._morph_controllers.pop(id, None)
        if ctrl is not None:
            ctrl.settle()
        self._morphing.discard(id)

        item = self._cola.obtener(id)
        posicion = item.posicion if item is not None else self.POSICION

        if not aviso.isVisible() or self._destruido:
            self._finalizar_salida(id)
            if done is not None:
                done()
            self.relayout(posicion)
            return

        motion = motion_of(aviso, reduced_motion=self._override_motion())
        motion.kill()

        base_z = int(self._stack_options.get("baseZ", 1000))
        if aviso.z_index == base_z:
            aviso.z_index = base_z + 1
        self._reordenar_z()

        def _completar() -> None:
            self._finalizar_salida(id)
            if done is not None:
                done()

        motion.to(
            {
                "y": motion.get("y") - float(self._config["exitDistance"]),
                "opacity": 0.0,
                "blur": float(self._config["exitBlur"]),
            },
            {
                "duration": float(self._config["exitDuration"]),
                "ease": Easing.easeInCubic,
                "on_complete": _completar,
            },
        )
        self.relayout(posicion)

    def _finalizar_salida(self, id: int) -> None:
        self._timers.limpiar(id)
        self.unbind(id)
        self._saliendo.discard(id)
        self._reinicios.pop(id, None)
        aviso = self._avisos.pop(id, None)
        if aviso is not None and not sip.isdeleted(aviso):
            kill_motion(aviso)
            aviso.hide()
            aviso.deleteLater()
        self._cola.quitar(id)

    def _crear_aviso(self, item: ItemAviso) -> Aviso:
        assert self._padre is not None
        aviso = Aviso(self._padre)
        aviso.setFixedWidth(self._ancho(item))
        aviso.preparar(self._datos(item))
        self._reinicios[item.id] = item.reinicios
        self.bind(aviso, item.id)
        self.enter(aviso, item.id)
        return aviso

    def _actualizar_aviso(self, aviso: Aviso, item: ItemAviso) -> None:
        datos = self._datos(item)
        aviso.setFixedWidth(self._ancho(item))
        aviso.preparar(datos)
        self._timers.limpiar(item.id)
        if not item.closing and item.duracion > 0:
            self._timers.iniciar(item.id, item.duracion)
            if item.posicion in self._expanded:
                self._timers.pausar(item.id)
        self._anunciar(item)

    def _sincronizar(self, items: list[ItemAviso] | None = None) -> None:
        if self._destruido or self._padre is None:
            return
        lista = self._cola.items if items is None else items
        activos_por_pos: set[str] = set()

        for item in lista:
            if item.closing:
                continue
            activos_por_pos.add(item.posicion)
            aviso = self._avisos.get(item.id)
            if aviso is None:
                self._crear_aviso(item)
            elif item.reinicios != self._reinicios.get(item.id, 0):
                self._actualizar_aviso(aviso, item)
                self._reinicios[item.id] = item.reinicios
                self.relayout(item.posicion)

        for item in lista:
            if not item.closing or item.id in self._saliendo:
                continue
            aviso = self._avisos.get(item.id)
            if aviso is None:
                self._cola.quitar(item.id)
                continue
            self.leave(aviso, item.id)

        for pos in tuple(self._expanded):
            if not self.itemsAt(pos):
                self._expanded.discard(pos)
                self._cancelar_collapse_timer(pos)

    def _al_expirar(self, id: int) -> None:
        item = self._cola.obtener(id)
        if item is not None and not item.closing:
            self._cola.descartar(id)

    def _al_cambiar_tema(self, *args: Any) -> None:
        if self._destruido:
            return
        for item_id, aviso in tuple(self._avisos.items()):
            if sip.isdeleted(aviso):
                continue
            item = self._cola.obtener(item_id)
            if item is None:
                continue
            aviso.aplicar_estilo(item.tipo, tint=item.tint)
            aviso.ajustar_tamano()
        posiciones = {item.posicion for item in self._cola.items if not item.closing}
        for pos in posiciones:
            self.relayout(pos, instant=True)

    def _al_destruir_padre(self, *args: Any) -> None:
        self.destroy(eliminar_widgets=False)
        self._padre_ref = None

    def destroy(self, *, eliminar_widgets: bool = True) -> None:
        if self._destruido:
            return
        self._destruido = True
        if self._padre is not None and not sip.isdeleted(self._padre):
            try:
                self._padre.removeEventFilter(self)
            except RuntimeError:
                pass
        self._cancelar_suscripcion()
        self._timers.limpiar_todos()
        for pos in tuple(self._collapse_timers.keys()):
            self._cancelar_collapse_timer(pos)
        if self._conectado_tema:
            try:
                if self._slot_tema is not None:
                    qconfig.themeChanged.disconnect(self._slot_tema)
            except (TypeError, RuntimeError):
                pass
            self._conectado_tema = False
            self._slot_tema = None
        for ctrl in tuple(self._morph_controllers.values()):
            ctrl.settle()
        self._morph_controllers.clear()
        self._morphing.clear()
        for item_id in tuple(self._detachers.keys()):
            self.unbind(item_id)
        for aviso in tuple(self._avisos.values()):
            if not sip.isdeleted(aviso):
                kill_motion(aviso)
                if eliminar_widgets:
                    aviso.hide()
                    aviso.deleteLater()
        self._avisos.clear()
        self._reinicios.clear()
        self._saliendo.clear()
        self._expanded.clear()
        for ref in (self._anunciador_amable_ref, self._anunciador_asertivo_ref):
            anunciador = ref()
            if anunciador is not None and not sip.isdeleted(anunciador):
                anunciador.close()
                anunciador.deleteLater()
        if hasattr(self, "_dragging"):
            self._dragging = None
        self._cola.descartar_todos()

    cerrar = destroy

    def eventFilter(self, objeto: QObject, evento: QEvent) -> bool:
        if getattr(self, "_destruido", True):
            return False
        padre = getattr(self, "_padre", None)
        if (
            padre is not None
            and objeto is padre
            and evento.type() == QEvent.Type.Resize
        ):
            posiciones = {item.posicion for item in self._cola.items if not item.closing}
            for pos in posiciones:
                self.relayout(pos, instant=True)
        return super().eventFilter(objeto, evento)

__all__ = ["HOST_DEFAULTS", "HOST_DEFECTO", "HostAvisos"]
