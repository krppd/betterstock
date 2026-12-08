"""Tokens de color y helpers adaptativos al tema para la migración Fluent.

Centraliza los colores que dependen del modo claro/oscuro para que las vistas
migradas no repitan literales hexadecimales en cada archivo.

Uso:
    from ui.fluent import color
    label.setStyleSheet(f"color: {color('texto')};")
"""
from __future__ import annotations

from collections.abc import Callable
from types import MethodType
from weakref import WeakMethod

from PyQt6.QtCore import QObject
from qfluentwidgets import isDarkTheme, qconfig

from ui.tema import COLORES, COLORES_OSCUROS


# Conserva los nombres de Fluent; toma el valor base de los tokens de la app.
_ALIAS = {
    "texto": "texto",
    "texto_suave": "texto_secundario",
    "texto_secundario": "texto_secundario",
    "fondo": "blanco",
    "fondo_suave": "fondo_suave",
    "fondo_tarjeta": "blanco",
    "borde": "borde_suave",
    "borde_suave": "borde_suave",
    "acento": "acento_fluent",
    "primario": "acento_fluent",
    "exito": "acento_esmeralda",
    "error": "rojo_texto",
    "alerta": "ambar_texto",
    "pastilla_positiva": "pastilla_positiva",
    "pastilla_negativa": "pastilla_negativa",
    "pastilla_alerta": "pastilla_alerta",
    "gris_medio": "gris_medio",
    "gris_apagado": "gris_apagado",
    "gris_linea": "gris_linea",
}

# Los roles con una superficie o contraste diferente conservan su tono propio.
CLARO = {
    **{nombre: COLORES[token] for nombre, token in _ALIAS.items()},
    "informacion": "#0284C7",
}

OSCURO = {
    **{nombre: COLORES_OSCUROS.get(token, COLORES[token]) for nombre, token in _ALIAS.items()},
    "texto_secundario": "#A0A0A0",
    "fondo": "#181818",
    "fondo_suave": "#1F1F1F",
    "fondo_tarjeta": "#232323",
    "borde": "#3A3A3A",
    "informacion": "#64B5F6",
    "gris_medio": "#9CA3AF",
    "gris_apagado": "#6B7280",
}


def es_oscuro() -> bool:
    try:
        return bool(isDarkTheme())
    except Exception:
        return False


def color(nombre: str) -> str:
    """Devuelve el valor del token `nombre` según el tema activo."""
    paleta = OSCURO if es_oscuro() else CLARO
    if nombre in paleta:
        return paleta[nombre]
    if nombre in CLARO:
        return CLARO[nombre]
    if nombre in OSCURO:
        return OSCURO[nombre]
    return nombre


def conectar_tema(callback: Callable[[], None]) -> None:
    """Aplica el tema y sus cambios sin extender la vida del dueño del método."""
    callback()
    if not isinstance(callback, MethodType):
        qconfig.themeChanged.connect(lambda *_: callback())
        return

    conexion = None

    def desconectar(*_) -> None:
        nonlocal conexion
        if conexion is not None:
            QObject.disconnect(conexion)
            conexion = None

    referencia = WeakMethod(callback, desconectar)

    def aplicar(*_) -> None:
        metodo = referencia()
        if metodo is not None:
            metodo()

    conexion = qconfig.themeChanged.connect(aplicar)
    if isinstance(callback.__self__, QObject):
        callback.__self__.destroyed.connect(desconectar)
