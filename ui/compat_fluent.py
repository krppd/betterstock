from __future__ import annotations

from inspect import signature

from PyQt6.QtCore import QEasingCurve

from ui.estilo_ventana import es_windows_10

_aplicado = False


def acepta_llamada(funcion, *args, **kwargs) -> bool:
    if not callable(funcion):
        return False
    try:
        signature(funcion).bind(*args, **kwargs)
    except (TypeError, ValueError):
        return False
    return True


def _arreglar_scroll_del_calendario() -> None:
    try:
        from qfluentwidgets.components.date_time.calendar_view import ScrollViewBase
    except ImportError:
        return
    original = getattr(ScrollViewBase, "_onFirstScrollFinished", None)
    if not acepta_llamada(original, None):
        return

    def _onFirstScrollFinished(self) -> None:
        try:
            barra = self.vScrollBar
            desconectar = barra.ani.finished.disconnect
            if not es_windows_10():
                barra.setScrollAnimation(300, QEasingCurve.Type.OutQuad)
        except (AttributeError, TypeError, RuntimeError):
            # Si cambió la barra o su animación, no tocar señales desconocidas.
            return
        try:
            desconectar(self._onFirstScrollFinished)
        except (TypeError, RuntimeError):
            # Ya desconectado, o destruido por Qt.
            pass

    ScrollViewBase._onFirstScrollFinished = _onFirstScrollFinished


def aplicar_parches() -> None:
    global _aplicado
    if _aplicado:
        return
    _arreglar_scroll_del_calendario()
    _aplicado = True
