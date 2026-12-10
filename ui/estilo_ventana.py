from __future__ import annotations

import ctypes
import sys

from PyQt6.QtCore import QEvent, QObject, QTimer
from PyQt6.QtWidgets import QApplication, QWidget

DWMWA_NCRENDERING_POLICY = 2
DWMNCRP_ENABLED = 2
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2
# Título oscuro inmersivo: el atributo actual es el 20 (Win10 20H1+); el 19
# es el que usaban las compilaciones previas.
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
S_OK = 0

GWL_STYLE = -16
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_FRAME = WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_FLAGS = SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED


class _MARGINS(ctypes.Structure):
    _fields_ = (
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    )


def es_windows_10() -> bool:
    if sys.platform != "win32":
        return False
    version = sys.getwindowsversion()
    return version.major == 10 and version.build < 22000


def aplicar_titulo_oscuro(ventana: QWidget, oscuro: bool) -> bool:
    """Pide a DWM el título oscuro/claro según el tema de la aplicación.

    Sin esto, Windows 10 pinta la barra de título siempre clara y el marco
    nativo contrasta con el contenido oscuro. No propaga excepciones y
    devuelve ``False`` fuera de Windows o si falta la API.
    """
    if sys.platform != "win32":
        return False
    try:
        from ctypes import wintypes

        manejador = wintypes.HWND(int(ventana.winId()))
        if not manejador:
            return False
        fijar_atributo = getattr(ctypes.windll.dwmapi, "DwmSetWindowAttribute", None)
        if fijar_atributo is None:
            return False
        fijar_atributo.argtypes = (
            wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD
        )
        fijar_atributo.restype = ctypes.c_long
        valor = wintypes.BOOL(oscuro)
        for atributo in (DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD):
            if fijar_atributo(
                manejador,
                atributo,
                ctypes.cast(ctypes.byref(valor), ctypes.c_void_p),
                ctypes.sizeof(valor),
            ) == S_OK:
                return True
        return False
    except Exception:
        return False


def _repintar_marco(ventana: QWidget) -> bool:
    """Recalcula el marco para que DWM repinte el titulo.

    Fijar el atributo inmersivo solo no alcanza: DWM guarda el valor
    pero no repinta la barra hasta el proximo recalculo del marco
    (probado en Win10 19044: readback en 1 con la barra todavia clara).
    """
    if sys.platform != "win32":
        return False
    try:
        from ctypes import wintypes

        manejador = wintypes.HWND(int(ventana.winId()))
        mover = getattr(ctypes.windll.user32, "SetWindowPos", None)
        if not manejador or mover is None:
            return False
        mover.argtypes = (
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        )
        mover.restype = wintypes.BOOL
        return bool(mover(manejador, None, 0, 0, 0, 0, SWP_FLAGS))
    except Exception:
        return False


def aplicar_titulo_oscuro_y_repintar(ventana: QWidget, oscuro: bool) -> bool:
    aplicado = aplicar_titulo_oscuro(ventana, oscuro)
    if aplicado:
        _repintar_marco(ventana)
    return aplicado


def acento_sistema_win10() -> str | None:
    """Color de acento elegido en Personalizacion (DWM), o None.

    En Win10 el acento lo manda el sistema: este valor alimenta el
    themeColor de Fluent (switches, sliders, focos). Devuelve None
    fuera de Win10 o si el color no sirve para contraste (casi
    negro/blanco), para caer al acento de marca.
    """
    if not es_windows_10():
        return None
    try:
        from ctypes import wintypes

        color = wintypes.DWORD(0)
        opaco = wintypes.BOOL(False)
        fijar = ctypes.windll.dwmapi.DwmGetColorizationColor
        fijar.argtypes = (ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.BOOL))
        fijar.restype = ctypes.c_long
        if fijar(ctypes.byref(color), ctypes.byref(opaco)) != S_OK:
            return None
        valor = color.value
        r, g, b = (valor >> 16) & 0xFF, (valor >> 8) & 0xFF, valor & 0xFF
        luminancia = (0.299 * r + 0.587 * g + 0.114 * b) / 255
        if luminancia < 0.08 or luminancia > 0.85:
            return None
        return f"#{r:02X}{g:02X}{b:02X}"
    except Exception:
        return None


def asegurar_menu_sistema(ventana: QWidget) -> bool:
    """Agrega WS_SYSMENU a una ventana frameless para que exista menu.

    Sin ese estilo, GetSystemMenu devuelve NULL en ventanas WS_POPUP
    (qframelesswindow) y no hay menu de sistema que mostrar, aunque la
    ventana sea perfectamente capaz de tenerlo.
    """
    if sys.platform != "win32":
        return False
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        manejador = wintypes.HWND(int(ventana.winId()))
        if not manejador:
            return False
        obtener = user32.GetWindowLongPtrW
        poner = user32.SetWindowLongPtrW
        obtener.restype = ctypes.c_ssize_t
        obtener.argtypes = (wintypes.HWND, ctypes.c_int)
        poner.restype = ctypes.c_ssize_t
        poner.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
        estilo = obtener(manejador, GWL_STYLE)
        if estilo & 0x00080000:  # WS_SYSMENU ya presente
            return True
        poner(manejador, GWL_STYLE, estilo | 0x00080000)
        # Sin FRAMECHANGED aca: qframelesswindow reescribe el estilo al
        # recalcular el marco y borraria el bit recien puesto.
        return True
    except Exception:
        return False


class _FiltroTituloOscuro(QObject):
    """Aplica el título según el tema a cada ventana que se muestra."""

    def eventFilter(self, objeto, evento) -> bool:  # noqa: N802 - API de Qt
        if (
            evento.type() in (QEvent.Type.Show, QEvent.Type.WindowActivate)
            and isinstance(objeto, QWidget)
            and objeto.isWindow()
        ):
            from qfluentwidgets import isDarkTheme

            # DWM descarta el atributo fijado antes de mapear la ventana:
            # en el Show todavia no es visible y el readback vuelve a 0.
            # Diferido al proximo turno del loop, ya visible, queda.
            QTimer.singleShot(
                0, lambda w=objeto: aplicar_titulo_oscuro_y_repintar(w, isDarkTheme())
            )
        return False


def instalar_filtro_titulo_oscuro() -> None:
    """Instala el filtro una sola vez en la aplicación."""
    aplicacion = QApplication.instance()
    if aplicacion is None or getattr(aplicacion, "_bt_filtro_titulo", None) is not None:
        return
    filtro = _FiltroTituloOscuro(aplicacion)
    aplicacion.installEventFilter(filtro)
    aplicacion._bt_filtro_titulo = filtro


def aplicar_estilo_ventana(ventana: QWidget) -> bool:
    """Refuerza el marco de DWM en las ventanas sin bordes de Fluent.

    ``FluentWindow`` (vía qframelesswindow) quita los estilos de marco y en
    Windows 10 la sombra no se materializa hasta que se reenvía
    ``WM_NCCALCSIZE`` con ``SWP_FRAMECHANGED``. No propaga excepciones y
    devuelve ``False`` fuera de Windows o si falta cualquier API.
    """
    if sys.platform != "win32":
        return False
    try:
        from ctypes import wintypes

        manejador = wintypes.HWND(int(ventana.winId()))
        if not manejador:
            return False

        dwmapi = ctypes.windll.dwmapi
        user32 = ctypes.windll.user32

        composicion_activa = getattr(dwmapi, "DwmIsCompositionEnabled", None)
        fijar_atributo = getattr(dwmapi, "DwmSetWindowAttribute", None)
        extender = getattr(dwmapi, "DwmExtendFrameIntoClientArea", None)
        mover = getattr(user32, "SetWindowPos", None)
        if None in (composicion_activa, fijar_atributo, extender, mover):
            return False

        composicion_activa.argtypes = (ctypes.POINTER(wintypes.BOOL),)
        composicion_activa.restype = ctypes.c_long
        composicion = wintypes.BOOL()
        if (
            composicion_activa(ctypes.byref(composicion)) != S_OK
            or not composicion.value
        ):
            return False

        # Get/SetWindowLongPtrW es la variante segura en 64 bits; en 32 bits
        # esos símbolos no existen y se cae a Get/SetWindowLongW.
        obtener_largo = getattr(user32, "GetWindowLongPtrW", None)
        poner_largo = getattr(user32, "SetWindowLongPtrW", None)
        tipo_largo = ctypes.c_ssize_t
        if obtener_largo is None or poner_largo is None:
            obtener_largo = user32.GetWindowLongW
            poner_largo = user32.SetWindowLongW
            tipo_largo = ctypes.c_long
        obtener_largo.argtypes = (wintypes.HWND, ctypes.c_int)
        obtener_largo.restype = tipo_largo
        poner_largo.argtypes = (wintypes.HWND, ctypes.c_int, tipo_largo)
        poner_largo.restype = tipo_largo

        estilo = obtener_largo(manejador, GWL_STYLE)
        poner_largo(manejador, GWL_STYLE, estilo | WS_FRAME)

        fijar_atributo.argtypes = (
            wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD
        )
        fijar_atributo.restype = ctypes.c_long
        politica = ctypes.c_int(DWMNCRP_ENABLED)
        fijar_atributo(
            manejador,
            DWMWA_NCRENDERING_POLICY,
            ctypes.cast(ctypes.byref(politica), ctypes.c_void_p),
            ctypes.sizeof(politica),
        )

        extender.argtypes = (wintypes.HWND, ctypes.POINTER(_MARGINS))
        extender.restype = ctypes.c_long
        margenes = _MARGINS(-1, -1, -1, -1)
        extender(manejador, ctypes.byref(margenes))

        mover.argtypes = (
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        )
        mover.restype = wintypes.BOOL
        mover(manejador, None, 0, 0, 0, 0, SWP_FLAGS)

        # Esquinas redondeadas recién en Windows 11 (build 22000+).
        if (
            hasattr(sys, "getwindowsversion")
            and sys.getwindowsversion().build >= 22000
        ):
            preferencia = ctypes.c_int(DWMWCP_ROUND)
            fijar_atributo(
                manejador,
                DWMWA_WINDOW_CORNER_PREFERENCE,
                ctypes.cast(ctypes.byref(preferencia), ctypes.c_void_p),
                ctypes.sizeof(preferencia),
            )
        return True
    except Exception:
        return False
