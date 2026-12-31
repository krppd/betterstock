from __future__ import annotations

from datetime import datetime

from models.turno import ArqueoTurno, Turno
from models.usuario import Usuario
from repositories.turno_repositorio import TurnoRepositorio
from repositories.venta_repositorio import VentaRepositorio
from services import arqueo
from utils.formato import diferencia as diferencia_montos


class ErrorTurno(ValueError):
    pass


class ServicioTurnos:
    def __init__(self, turnos: TurnoRepositorio, ventas: VentaRepositorio, caja=None) -> None:
        self._turnos = turnos
        self._ventas = ventas
        self._caja = caja

    @property
    def caja(self):
        return self._caja

    @caja.setter
    def caja(self, valor):
        self._caja = valor

    def inicializar(self) -> None:
        self._turnos.inicializar()

    def abierto(self) -> Turno | None:
        return self._turnos.abierto()

    def abrir(self, fondo_inicial: float, usuario: str,
             notas: str = "") -> Turno:
        turno_abierto = self.abierto()
        if turno_abierto is not None:
            raise ErrorTurno(
                "Ya hay un turno abierto por "
                f"{turno_abierto.usuario_apertura or 'otro usuario'}.")
        if fondo_inicial < 0:
            raise ErrorTurno("El fondo inicial no puede ser negativo.")
        momento = datetime.now()
        turno = Turno(
            momento.date(), momento.strftime("%H:%M:%S"), usuario,
            fondo_inicial, notas=notas)
        self._turnos.agregar(turno)
        return turno

    def arqueo(self, turno: Turno | None = None) -> ArqueoTurno:
        turno = turno if turno is not None else self.abierto()
        if turno is None:
            raise ErrorTurno("No hay un turno abierto.")
        intervalo = turno.intervalo(datetime.now())
        desde, hasta = intervalo.inicio[0], intervalo.fin[0]
        ventas = [
            venta for venta in self._ventas.listar_rango(desde, hasta)
            if not venta.anulada and intervalo.contiene(venta.fecha, venta.hora)
        ]
        movimientos = self._caja.listar_intervalo(intervalo) if self._caja else []
        devoluciones = arqueo.devoluciones(self._turnos.ruta_archivo, desde, hasta, intervalo.contiene)
        resumen = arqueo.calcular(
            ventas, movimientos, devoluciones, con_fondo=turno.fondo_inicial > 0)
        return ArqueoTurno(
            turno, resumen.medios, len(ventas),
            ventas_efectivo_brutas=resumen.ventas_efectivo,
            egresos=resumen.egresos,
            ingresos=resumen.ingresos,
            devoluciones_total=resumen.devoluciones,
        )

    def cerrar(self, declarado: float, usuario: str, permiso: str,
               notas: str = "") -> Turno:
        turno = self.abierto()
        if turno is None:
            raise ErrorTurno("No hay un turno abierto.")
        if (turno.usuario_apertura
                and not Usuario.es_admin(permiso)
                and turno.usuario_apertura.casefold() != usuario.strip().casefold()):
            raise ErrorTurno(
                "Solo quien abrió el turno o un administrador puede cerrarlo.")
        arqueo = self.arqueo(turno)
        diferencia = float(diferencia_montos(
            declarado, arqueo.efectivo_esperado))
        turno.cerrar(datetime.now(), usuario, arqueo, declarado, diferencia, notas)
        self._turnos.actualizar(turno)
        return turno

    def historial(self, limite: int | None = 30) -> list[Turno]:
        return self._turnos.historial(limite)

    def sugerir_fondo(self) -> float:
        cerrados = [turno for turno in self._turnos.listar() if turno.cerrado]
        return cerrados[-1].declarado if cerrados else 0.0
