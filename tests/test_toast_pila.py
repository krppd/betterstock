from __future__ import annotations

import math

from ui.widgets.toast.cola import TOAST_POSITIONS
from ui.widgets.toast.pila import (
    ESCALA_PASO,
    GAP,
    MAX_VISIBLES,
    MIN_ESCALA,
    PEEK,
    Z_BASE,
    Slot,
    calcular_pila,
    stack_direction,
    stack_x_percent,
)

def test_direction_y_x_percent_ocho_posiciones() -> None:
    for pos in ("top-left", "top-center", "top-right", "center-left", "center-right"):
        assert stack_direction(pos) == 1
    for pos in ("bottom-left", "bottom-center", "bottom-right"):
        assert stack_direction(pos) == -1
    for pos in TOAST_POSITIONS:
        assert stack_x_percent(pos) == (-50 if pos.endswith("center") else 0)

def test_collapsed_aritmetica_fiel_al_js() -> None:
    slots = calcular_pila(8, posicion="top-center")
    assert len(slots) == 8
    assert isinstance(slots[0], Slot)
    assert [s.y for s in slots] == [r * PEEK for r in range(8)]
    assert [s.z_index for s in slots] == [Z_BASE - r for r in range(8)]
    assert [s.visible for s in slots] == [r < MAX_VISIBLES for r in range(8)]
    assert [s.opacity for s in slots] == [1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    assert [s.x_percent for s in slots] == [-50] * 8

    esperadas = [max(MIN_ESCALA, 1.0 - r * ESCALA_PASO) for r in range(8)]
    for s, esp in zip(slots, esperadas, strict=True):
        assert math.isclose(s.scale, esp, rel_tol=1e-9)
    assert slots[7].scale == 0.7

def test_bottom_crece_hacia_arriba() -> None:
    slots = calcular_pila(4, posicion="bottom-right")
    assert [s.y for s in slots] == [0, -PEEK, -PEEK * 2, -PEEK * 3]
    assert [s.x_percent for s in slots] == [0, 0, 0, 0]

def test_expandida_acumula_alturas_reales_y_gap() -> None:
    slots = calcular_pila(3, posicion="top-left", expandido=True, alturas=(40, 55, 30))
    assert [s.y for s in slots] == [0, 40 + GAP, 40 + GAP + 55 + GAP]
    assert all(s.scale == 1.0 and s.opacity == 1.0 and s.visible for s in slots)

    slots_abajo = calcular_pila(2, posicion="bottom-center", expandido=True, alturas=(30,))
    assert [s.y for s in slots_abajo] == [0, -(30 + GAP)]
    assert [s.x_percent for s in slots_abajo] == [-50, -50]

def test_opciones_y_cantidad_cero() -> None:
    slots = calcular_pila(
        3,
        posicion="center-right",
        opciones={"peek": 20, "maxVisible": 1, "scaleStep": 0.1, "baseZ": 50},
    )
    assert [s.y for s in slots] == [0, 20, 40]
    assert [s.scale for s in slots] == [1.0, 0.9, 0.8]
    assert [s.visible for s in slots] == [True, False, False]
    assert [s.z_index for s in slots] == [50, 49, 48]

    assert calcular_pila(0, posicion="top-center") == []
    assert calcular_pila(-2, posicion="top-center") == []
