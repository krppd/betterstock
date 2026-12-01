from __future__ import annotations

from PyQt6.QtCore import QObject
from PyQt6.QtTest import QTest

from ui.widgets.toast.temporizadores import Temporizadores, TemporizadoresAvisos

class _Receptor(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.vencidos: list[int] = []

    def al_expirar(self, id: int) -> None:
        self.vencidos.append(id)

def test_expira_una_sola_vez(aplicacion_global) -> None:
    receptor = _Receptor()
    timers = Temporizadores(receptor.al_expirar, receptor)
    timers.iniciar(7, 80)
    assert timers.tiene(7)
    QTest.qWait(250)
    assert receptor.vencidos == [7]
    assert not timers.tiene(7)

def test_pausa_conserva_el_restante_y_reanuda_desde_ahi(aplicacion_global) -> None:
    receptor = _Receptor()
    timers = Temporizadores(receptor.al_expirar, receptor)
    timers.iniciar(1, 400)

    QTest.qWait(100)
    timers.pausar(1)
    restante = timers.restante(1)
    assert restante is not None and 0 < restante <= 400

    QTest.qWait(300)
    assert receptor.vencidos == []

    timers.reanudar(1)
    QTest.qWait(150)
    assert receptor.vencidos == []

    QTest.qWait(300)
    assert receptor.vencidos == [1]

def test_duracion_cero_o_none_nunca_expira(aplicacion_global) -> None:
    receptor = _Receptor()
    timers = Temporizadores(receptor.al_expirar, receptor)
    timers.iniciar(1, 0)
    timers.iniciar(2, None)
    assert not timers.tiene(1)
    assert not timers.tiene(2)
    QTest.qWait(120)
    assert receptor.vencidos == []

def test_reiniciar_reemplaza_el_timer_anterior(aplicacion_global) -> None:
    receptor = _Receptor()
    timers = Temporizadores(receptor.al_expirar, receptor)
    timers.iniciar(1, 120)
    QTest.qWait(60)
    timers.iniciar(1, 300)
    QTest.qWait(150)
    assert receptor.vencidos == []
    QTest.qWait(260)
    assert receptor.vencidos == [1]

def test_limpiar_y_limpiar_todos(aplicacion_global) -> None:
    receptor = _Receptor()
    timers = Temporizadores(receptor.al_expirar, receptor)
    timers.iniciar(1, 100)
    timers.limpiar(1)
    assert not timers.tiene(1)

    timers.iniciar(2, 100)
    timers.iniciar(3, 100)
    timers.limpiar_todos()
    assert not timers.tiene(2)
    assert not timers.tiene(3)

    QTest.qWait(180)
    assert receptor.vencidos == []

def test_alias_de_nombre_largo(aplicacion_global) -> None:
    assert TemporizadoresAvisos is Temporizadores
