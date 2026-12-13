from __future__ import annotations

import sys

from PyQt6.QtCore import QEasingCurve, QEvent, QObject, QPropertyAnimation, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtWidgets import QAbstractScrollArea, QAbstractItemView, QApplication, QScrollBar

from services.preferencias import CLAVE_REDUCIR_ANIMACIONES, reducir_animaciones
from ui.estilo_ventana import es_windows_10 as _es_windows_10

DURACION_MS = 150
PASO_RUEDA_PX = 40


def _windows_reduce_animaciones(consulta=None) -> bool:
    """SPI_GETCLIENTAREAANIMATION: un fallo de consulta no anula la opción local."""
    if sys.platform != "win32" and consulta is None:
        return False
    import ctypes

    try:
        consulta = consulta or ctypes.windll.user32.SystemParametersInfoW
        habilitadas = ctypes.c_int(1)
        return bool(consulta(0x1042, 0, ctypes.byref(habilitadas), 0)) and not habilitadas.value
    except (AttributeError, OSError):
        return False


def _vista(objeto: QObject) -> QAbstractItemView | None:
    actual = objeto
    while actual is not None:
        if isinstance(actual, QAbstractItemView):
            return actual
        actual = actual.parent()
    return None


def _horizontal(evento) -> bool:
    if evento.modifiers() & Qt.KeyboardModifier.ShiftModifier:
        return True
    delta = evento.angleDelta()
    return abs(delta.x()) > abs(delta.y())


def _pixeles(evento, horizontal: bool) -> int:
    bruto = evento.pixelDelta()
    if not bruto.isNull():
        return bruto.x() if horizontal else bruto.y()
    delta = evento.angleDelta()
    componente = (delta.x() or delta.y()) if horizontal else delta.y()
    return round(componente / 120 * PASO_RUEDA_PX)


class FiltroScrollSuave(QObject):

    def __init__(self, padre: QObject | None = None) -> None:
        super().__init__(padre)
        self._reducir_al_inicio = reducir_animaciones()
        self._animaciones: dict[int, QPropertyAnimation] = {}
        self._pendiente: dict[int, int] = {}

    def eventFilter(self, objetivo: QObject, evento) -> bool:
        tipo = evento.type()
        if tipo == QEvent.Type.Wheel:
            return self._rueda(objetivo, evento)
        if (
            self._pendiente
            and tipo == QEvent.Type.DynamicPropertyChange
            and objetivo is QApplication.instance()
            and evento.propertyName() == CLAVE_REDUCIR_ANIMACIONES.encode()
            and objetivo.property(CLAVE_REDUCIR_ANIMACIONES)
        ):
            for clave in tuple(self._pendiente):
                animacion = self._animaciones.get(clave)
                if animacion is not None:
                    animacion.setCurrentTime(animacion.duration())
        return False

    def _rueda(self, objetivo: QObject, evento) -> bool:
        vista = _vista(objetivo)
        if vista is None or objetivo is not vista.viewport():
            return False
        if evento.modifiers() & Qt.KeyboardModifier.ControlModifier:
            return False
        horizontal = _horizontal(evento)
        barra = vista.horizontalScrollBar() if horizontal else vista.verticalScrollBar()
        pixeles = _pixeles(evento, horizontal)
        if (pixeles > 0 and barra.value() == barra.minimum()) or (
            pixeles < 0 and barra.value() == barra.maximum()
        ):
            self._detener(barra)
            padre = vista.parentWidget()
            while padre is not None:
                if isinstance(padre, QAbstractScrollArea):
                    externa = padre.horizontalScrollBar() if horizontal else padre.verticalScrollBar()
                    if ((pixeles > 0 and externa.value() > externa.minimum())
                            or (pixeles < 0 and externa.value() < externa.maximum())):
                        viewport = padre.viewport()
                        copia = QWheelEvent(
                            viewport.mapFromGlobal(evento.globalPosition()), evento.globalPosition(),
                            evento.pixelDelta(), evento.angleDelta(), evento.buttons(), evento.modifiers(),
                            evento.phase(), evento.inverted(), device=evento.pointingDevice(),
                        )
                        copia.ignore()
                        QApplication.sendEvent(viewport, copia)
                        return copia.isAccepted()
                padre = padre.parentWidget()
            evento.ignore()
            return False
        modo = vista.horizontalScrollMode() if horizontal else vista.verticalScrollMode()
        if modo != QAbstractItemView.ScrollMode.ScrollPerPixel or pixeles == 0:
            return False
        if not evento.pixelDelta().isNull():
            self._detener(barra)
            barra.setValue(barra.value() - pixeles)
            return True
        local = QApplication.instance().property(CLAVE_REDUCIR_ANIMACIONES)
        if (
            (self._reducir_al_inicio if local is None else local)
            or barra.isSliderDown()
            or _es_windows_10()
            or _windows_reduce_animaciones()
        ):
            self._detener(barra)
            barra.setValue(barra.value() - pixeles)
            return True
        self._animar(barra, pixeles)
        return True

    def _animar(self, barra: QScrollBar, pixeles: int) -> None:
        clave = id(barra)
        animacion = self._animaciones.get(clave)
        if animacion is None:
            animacion = QPropertyAnimation(barra, b"value", barra)
            animacion.setDuration(DURACION_MS)
            animacion.setEasingCurve(QEasingCurve.Type.OutCubic)
            animacion.finished.connect(lambda k=clave: self._pendiente.pop(k, None))
            barra.destroyed.connect(lambda _obj=None, k=clave: self._olvidar(k))
            self._animaciones[clave] = animacion
            self._pendiente[clave] = barra.value()
        destino = self._pendiente.get(clave, barra.value()) - pixeles
        destino = max(barra.minimum(), min(barra.maximum(), destino))
        self._pendiente[clave] = destino
        if animacion.state() == QPropertyAnimation.State.Running:
            animacion.stop()
        animacion.setStartValue(barra.value())
        animacion.setEndValue(destino)
        animacion.start()

    def _detener(self, barra: QScrollBar) -> None:
        animacion = self._animaciones.get(id(barra))
        if animacion is not None:
            animacion.stop()
        self._pendiente.pop(id(barra), None)

    def _olvidar(self, clave: int) -> None:
        self._animaciones.pop(clave, None)
        self._pendiente.pop(clave, None)

    def _limpiar(self) -> None:
        for animacion in self._animaciones.values():
            if animacion.state() == QPropertyAnimation.State.Running:
                animacion.stop()
        self._animaciones.clear()
        self._pendiente.clear()


def instalar_scroll_suave(aplicacion: QApplication) -> FiltroScrollSuave:
    filtro = FiltroScrollSuave(aplicacion)
    aplicacion.installEventFilter(filtro)
    aplicacion.aboutToQuit.connect(filtro._limpiar)
    return filtro
