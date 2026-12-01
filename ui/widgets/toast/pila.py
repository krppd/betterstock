from __future__ import annotations

from collections import namedtuple
from collections.abc import Mapping, Sequence
from typing import Any

PEEK = 16
ESCALA_PASO = 0.05
MIN_ESCALA = 0.7
MAX_VISIBLES = 3
GAP = 8
Z_BASE = 1000

STACK_DEFAULTS: dict[str, Any] = {
    "peek": PEEK,
    "scaleStep": ESCALA_PASO,
    "minScale": MIN_ESCALA,
    "maxVisible": MAX_VISIBLES,
    "gap": GAP,
    "baseZ": Z_BASE,
}

Slot = namedtuple("Slot", "y scale opacity visible x_percent z_index")

def stack_direction(posicion: str) -> int:
    return -1 if posicion.startswith("bottom") else 1

direccion_pila = stack_direction

def stack_x_percent(posicion: str) -> int:
    return -50 if posicion.endswith("center") else 0

x_percent_pila = stack_x_percent

def _leer(opciones: Mapping[str, Any], nombres: Sequence[str], defecto: Any) -> Any:
    for nombre in nombres:
        if nombre in opciones:
            return opciones[nombre]
    return defecto

def calcular_pila(
    count: int,
    *,
    posicion: str,
    expandido: bool = False,
    alturas: Sequence[int] | None = None,
    opciones: Mapping[str, Any] | None = None,
) -> list[Slot]:
    ajustes = opciones or {}
    peek = int(_leer(ajustes, ("peek",), PEEK))
    escala_paso = float(_leer(ajustes, ("scaleStep", "scale_step", "escala_paso"), ESCALA_PASO))
    min_escala = float(_leer(ajustes, ("minScale", "min_scale", "min_escala"), MIN_ESCALA))
    max_visibles = int(_leer(ajustes, ("maxVisible", "max_visible", "max_visibles"), MAX_VISIBLES))
    gap = int(_leer(ajustes, ("gap",), GAP))
    z_base = int(_leer(ajustes, ("baseZ", "base_z", "z_base"), Z_BASE))

    direccion = stack_direction(posicion)
    x_percent = stack_x_percent(posicion)
    altos = list(alturas or ())
    slots: list[Slot] = []
    acumulado = 0

    for rank in range(max(0, count)):
        if expandido:
            alto = int(altos[rank]) if rank < len(altos) else 0
            slots.append(
                Slot(
                    y=direccion * acumulado,
                    scale=1.0,
                    opacity=1.0,
                    visible=True,
                    x_percent=x_percent,
                    z_index=z_base - rank,
                )
            )
            acumulado += alto + gap
            continue

        visible = rank < max_visibles
        slots.append(
            Slot(
                y=direccion * rank * peek,
                scale=max(min_escala, 1.0 - rank * escala_paso),
                opacity=1.0 if visible else 0.0,
                visible=visible,
                x_percent=x_percent,
                z_index=z_base - rank,
            )
        )

    return slots

__all__ = [
    "ESCALA_PASO",
    "GAP",
    "MAX_VISIBLES",
    "MIN_ESCALA",
    "PEEK",
    "STACK_DEFAULTS",
    "Z_BASE",
    "Slot",
    "calcular_pila",
    "direccion_pila",
    "stack_direction",
    "stack_x_percent",
    "x_percent_pila",
]
