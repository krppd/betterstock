from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Literal

TipoAviso = Literal["success", "info", "warning", "error", "neutral"]

TIPOS: tuple[str, ...] = ("success", "info", "warning", "error", "neutral")

TOAST_POSITIONS: tuple[str, ...] = (
    "top-left",
    "top-center",
    "top-right",
    "center-left",
    "center-right",
    "bottom-left",
    "bottom-center",
    "bottom-right",
)
POSICIONES = TOAST_POSITIONS

VARIANT_ICON: dict[str, str | None] = {
    "success": "check_circle",
    "error": "error",
    "warning": "warning",
    "info": "info",
    "neutral": None,
}

ALIAS_TIPOS: dict[str, str] = {
    "aviso": "info",
    "limite": "warning",
    "límite": "warning",
    "vencimiento": "warning",
    "critico": "error",
    "crítico": "error",
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "position": "top-center",
    "duration": 4000,
    "max": 5,
}
CONFIG_POR_DEFECTO = DEFAULT_SETTINGS

ICONO_AUTO = object()

def normalizar_tipo(tipo: str | None) -> str:
    limpio = (tipo or "info").strip().lower()
    limpio = ALIAS_TIPOS.get(limpio, limpio)
    return limpio if limpio in TIPOS else "info"

@dataclass(slots=True)
class Fila:

    nombre: str
    badge: str = ""
    critico: bool = False

@dataclass(slots=True)
class ItemAviso:

    id: int
    mensaje: str = ""
    titulo: str | None = None
    tipo: str = "neutral"
    icono: str | None = None
    posicion: str = "top-center"
    duracion: int = 4000
    key: str | None = None
    origen: Any = None
    estilo_origen: Mapping[str, Any] | None = None
    component: Any = None
    props: dict[str, Any] = field(default_factory=dict)
    tint: Mapping[str, str] | None = None
    contenido: Any = None
    closable: bool = False
    closing: bool = False
    reinicios: int = 0

    @property
    def variant(self) -> str:
        return self.tipo

    @property
    def icon(self) -> str | None:
        return self.icono

    @property
    def position(self) -> str:
        return self.posicion

    @property
    def duration(self) -> int:
        return self.duracion

    @property
    def message(self) -> str:
        return self.mensaje

    @property
    def origin(self) -> Any:
        return self.origen

    @property
    def origin_style(self) -> Mapping[str, Any] | None:
        return self.estilo_origen

    @property
    def restarted_at(self) -> int:
        return self.reinicios

def _normalizar_config(patch: Mapping[str, Any]) -> dict[str, Any]:
    normalizado: dict[str, Any] = {}
    if "position" in patch:
        normalizado["position"] = patch["position"]
    if "posicion" in patch:
        normalizado["position"] = patch["posicion"]
    if "duration" in patch:
        normalizado["duration"] = max(0, int(patch["duration"] or 0))
    if "duracion" in patch:
        normalizado["duration"] = max(0, int(patch["duracion"] or 0))
    if "max" in patch:
        normalizado["max"] = int(patch["max"] if patch["max"] is not None else 5)
    return normalizado

class ColaAvisos:

    def __init__(self, config: Mapping[str, Any] | None = None) -> None:
        self._config: dict[str, Any] = dict(DEFAULT_SETTINGS)
        if config:
            self._config.update(_normalizar_config(config))
        self._items: list[ItemAviso] = []
        self._suscriptores: list[Callable[[list[ItemAviso]], None]] = []
        self._siguiente_id = 0

    @property
    def items(self) -> list[ItemAviso]:
        return list(self._items)

    @property
    def config(self) -> dict[str, Any]:
        return {
            **self._config,
            "posicion": self._config["position"],
            "duracion": self._config["duration"],
        }

    def getItems(self) -> list[ItemAviso]:
        return list(self._items)

    def getSettings(self) -> dict[str, Any]:
        return dict(self._config)

    def _emitir(self) -> None:
        vista = list(self._items)
        for callback in tuple(self._suscriptores):
            callback(vista)

    def _reemplazar(self, actualizado: ItemAviso) -> None:
        self._items = [
            actualizado if item.id == actualizado.id else item for item in self._items
        ]
        self._emitir()

    def mostrar(
        self,
        opciones: Mapping[str, Any] | None = None,
        **cambios: Any,
    ) -> int:
        datos: dict[str, Any] = dict(opciones or {})
        datos.update(cambios)

        mensaje = str(
            datos.get("mensaje", datos.get("message", "")) or ""
        )
        titulo = datos.get("titulo")

        if "tipo" in datos and datos["tipo"] is not None:
            tipo_raw = str(datos["tipo"])
        elif "variant" in datos and datos["variant"] is not None:
            tipo_raw = str(datos["variant"])
        else:
            tipo_raw = "neutral"
        limpio = tipo_raw.strip().lower()
        limpio = ALIAS_TIPOS.get(limpio, limpio)
        tipo = limpio if limpio in TIPOS else limpio or "neutral"

        pos_raw = datos.get("posicion", datos.get("position"))
        if pos_raw in TOAST_POSITIONS:
            posicion = pos_raw
        elif tipo == "success":
            # Las confirmaciones van al centro; el resto de los avisos, a la derecha.
            posicion = self._config["position"] if self._config["position"] in TOAST_POSITIONS else "top-center"
        else:
            posicion = "top-right"

        dur_raw = datos.get("duracion", datos.get("duration"))
        if dur_raw is None:
            dur_raw = self._config["duration"]
        duracion = max(0, int(dur_raw or 0))

        if "icono" in datos and datos["icono"] is not ICONO_AUTO:
            icono = datos["icono"]
        elif "icon" in datos and datos["icon"] is not ICONO_AUTO:
            icono = datos["icon"]
        else:
            icono = VARIANT_ICON.get(tipo)

        closable_raw = datos.get("closable")
        if closable_raw is None:
            closable = duracion == 0
        else:
            closable = bool(closable_raw)

        key = datos.get("key") or None
        origen = datos.get("origen", datos.get("origin", datos.get("originElement")))
        estilo_origen = datos.get(
            "estilo_origen",
            datos.get("origin_style", datos.get("originStyle", datos.get("originElementProps"))),
        )
        component = datos.get("component")
        props = dict(datos.get("props") or {})
        tint = datos.get("tint")
        contenido = datos.get("contenido")

        if key:
            existente = next(
                (item for item in self._items if item.key == key and not item.closing),
                None,
            )
            if existente is not None:
                actualizado = replace(
                    existente,
                    mensaje=mensaje,
                    titulo=titulo,
                    tipo=tipo,
                    posicion=posicion,
                    icono=icono,
                    duracion=duracion,
                    tint=tint,
                    props=props,
                    contenido=contenido,
                    closable=closable,
                    reinicios=existente.reinicios + 1,
                )
                self._reemplazar(actualizado)
                return existente.id

        self._siguiente_id += 1
        item = ItemAviso(
            id=self._siguiente_id,
            key=key,
            mensaje=mensaje,
            titulo=titulo,
            tipo=tipo,
            icono=icono,
            posicion=posicion,
            duracion=duracion,
            origen=origen,
            estilo_origen=estilo_origen,
            component=component,
            props=props,
            tint=tint,
            contenido=contenido,
            closable=closable,
            closing=False,
            reinicios=0,
        )
        self._items = [*self._items, item]
        self._emitir()

        self.enforceLimit(posicion)
        return item.id

    show = mostrar

    def enforceLimit(self, posicion: str) -> None:
        maximo = self._config.get("max", 5)
        if not maximo or int(maximo) <= 0:
            return
        vivos = [
            item for item in self._items if item.posicion == posicion and not item.closing
        ]
        sobrantes = len(vivos) - int(maximo)
        for item in vivos[: max(0, sobrantes)]:
            self.descartar(item.id)

    enforce_limit = enforceLimit

    def descartar(self, id: int) -> None:
        item = self.obtener(id)
        if item is None or item.closing:
            return
        self._reemplazar(replace(item, closing=True))

    dismiss = descartar

    def descartar_todos(self) -> None:
        vivos = [item for item in self._items if not item.closing]
        if not vivos:
            return
        self._items = [
            replace(item, closing=True) if not item.closing else item
            for item in self._items
        ]
        self._emitir()

    dismissAll = descartar_todos
    dismiss_all = descartar_todos

    def quitar(self, id: int) -> bool:
        restantes = [item for item in self._items if item.id != id]
        if len(restantes) == len(self._items):
            return False
        self._items = restantes
        self._emitir()
        return True

    remove = quitar

    def obtener(self, id: int) -> ItemAviso | None:
        return next((item for item in self._items if item.id == id), None)

    get = obtener

    def suscribir(self, callback: Callable[[list[ItemAviso]], None]) -> Callable[[], None]:
        self._suscriptores.append(callback)

        def desuscribir() -> None:
            if callback in self._suscriptores:
                self._suscriptores.remove(callback)

        return desuscribir

    subscribe = suscribir

    def configurar(self, patch: Mapping[str, Any] | None = None, **cambios: Any) -> None:
        combinado: dict[str, Any] = dict(patch or {})
        combinado.update(cambios)
        self._config.update(_normalizar_config(combinado))

    configure = configurar

__all__ = [
    "ALIAS_TIPOS",
    "CONFIG_POR_DEFECTO",
    "DEFAULT_SETTINGS",
    "ICONO_AUTO",
    "POSICIONES",
    "TIPOS",
    "TOAST_POSITIONS",
    "VARIANT_ICON",
    "ColaAvisos",
    "Fila",
    "ItemAviso",
    "TipoAviso",
    "normalizar_tipo",
]
