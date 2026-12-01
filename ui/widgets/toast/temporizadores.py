from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PyQt6.QtCore import QElapsedTimer, QObject, QTimer

@dataclass(slots=True)
class _Entrada:
    timer: QTimer
    transcurrido: QElapsedTimer
    restante: int
    activo: bool

class Temporizadores(QObject):

    def __init__(
        self,
        al_expirar: Callable[[int], None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._al_expirar = al_expirar
        self._entradas: dict[int, _Entrada] = {}

    def iniciar(self, id: int, ms: int | None) -> None:
        self.limpiar(id)
        if not ms or ms <= 0:
            return

        timer = QTimer(self)
        timer.setSingleShot(True)
        transcurrido = QElapsedTimer()
        entrada = _Entrada(
            timer=timer,
            transcurrido=transcurrido,
            restante=int(ms),
            activo=True,
        )
        self._entradas[id] = entrada
        timer.timeout.connect(lambda t=timer: self._al_vencer(id, t))
        transcurrido.start()
        timer.start(int(ms))

    def _al_vencer(self, id: int, timer: QTimer) -> None:
        entrada = self._entradas.get(id)
        if entrada is None or entrada.timer is not timer:
            return
        self._entradas.pop(id, None)
        timer.deleteLater()
        self._al_expirar(id)

    def pausar(self, id: int) -> None:
        entrada = self._entradas.get(id)
        if entrada is None or not entrada.activo:
            return
        entrada.restante = max(
            0, entrada.restante - entrada.transcurrido.elapsed()
        )
        entrada.timer.stop()
        entrada.transcurrido.invalidate()
        entrada.activo = False

    def reanudar(self, id: int) -> None:
        entrada = self._entradas.get(id)
        if entrada is None or entrada.activo:
            return
        if entrada.restante <= 0:
            self._entradas.pop(id, None)
            entrada.timer.deleteLater()
            self._al_expirar(id)
            return
        entrada.transcurrido.restart()
        entrada.timer.start(max(1, entrada.restante))
        entrada.activo = True

    def limpiar(self, id: int) -> None:
        entrada = self._entradas.pop(id, None)
        if entrada is not None:
            entrada.timer.stop()
            entrada.timer.deleteLater()

    def limpiar_todos(self) -> None:
        for entrada in self._entradas.values():
            entrada.timer.stop()
            entrada.timer.deleteLater()
        self._entradas.clear()

    def tiene(self, id: int) -> bool:
        return id in self._entradas

    def restante(self, id: int) -> int | None:
        entrada = self._entradas.get(id)
        if entrada is None:
            return None
        if not entrada.activo:
            return entrada.restante
        return max(0, entrada.restante - entrada.transcurrido.elapsed())

TemporizadoresAvisos = Temporizadores
