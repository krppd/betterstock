from __future__ import annotations

from datetime import date, datetime
import logging

from models.turno import ArqueoTurno, Turno
from repositories.turno_repositorio import TurnoRepositorio
from repositories.venta_repositorio import VentaRepositorio
from repositories.sqlite import ruta_db
from services import arqueo
from services.excepciones import ErrorValidacion
from utils import nucleo


logger = logging.getLogger(__name__)


class ErrorTurno(ValueError):
    pass


def _turno_desde_nativo(datos: dict) -> Turno:
    return Turno(
        date.fromisoformat(datos["fecha_apertura"]),
        datos["hora_apertura"],
        datos["usuario_apertura"],
        datos["fondo_inicial"],
        date.fromisoformat(datos["fecha_cierre"]) if datos["fecha_cierre"] else None,
        datos["hora_cierre"],
        datos["usuario_cierre"],
        datos["cantidad_ventas"],
        datos["total_esperado"],
        datos["efectivo_esperado"],
        datos["declarado"],
        datos["diferencia"],
        datos["sobrante"],
        datos["faltante"],
        datos["medios"],
        datos["notas"],
        datos["estado"],
        id_turno=datos["id_turno"],
    )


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
        try:
            datos = nucleo.nativo.turno_abierto(
                str(ruta_db(self._turnos.ruta_archivo)))
        except ErrorValidacion as error:
            raise ErrorTurno(str(error)) from error
        return _turno_desde_nativo(datos) if datos is not None else None

    def abrir(self, fondo_inicial: float, usuario: str,
             notas: str = "") -> Turno:
        momento = datetime.now()
        hora = momento.strftime("%H:%M:%S")
        try:
            identificador = nucleo.nativo.turno_abrir(
                str(ruta_db(self._turnos.ruta_archivo)),
                momento.date().isoformat(), hora, usuario,
                fondo_inicial, notas)
        except (ErrorValidacion, ValueError) as error:
            raise ErrorTurno(str(error)) from error
        return Turno(
            momento.date(), hora, usuario, fondo_inicial,
            notas=notas, id_turno=identificador)

    def arqueo(self, turno: Turno | None = None) -> ArqueoTurno:
        momento = datetime.now()
        datos_turno = None
        if turno is not None:
            datos_turno = (
                turno.fecha_apertura.isoformat(), turno.hora_apertura,
                turno.fondo_inicial,
                turno.fecha_cierre.isoformat() if turno.fecha_cierre else None,
                turno.hora_cierre, turno.cerrado)
        try:
            datos = nucleo.nativo.turno_arqueo(
                str(ruta_db(self._turnos.ruta_archivo)),
                datos_turno, momento.date().isoformat(),
                momento.strftime("%H:%M:%S"))
        except (ErrorValidacion, ValueError) as error:
            raise ErrorTurno(str(error)) from error
        if datos["advertencia"]:
            logger.warning(
                "No se pudieron leer las devoluciones para el arqueo de turno: %s",
                datos["advertencia"])
        if turno is None:
            turno = _turno_desde_nativo(datos["turno"])
        resumen = arqueo.resumen_nativo(datos)
        return ArqueoTurno(
            turno, resumen.medios, datos["cantidad_ventas"],
            ventas_efectivo_brutas=resumen.ventas_efectivo,
            egresos=resumen.egresos,
            ingresos=resumen.ingresos,
            devoluciones_total=resumen.devoluciones,
        )

    def cerrar(self, declarado: float, usuario: str, permiso: str,
               notas: str = "") -> Turno:
        momento = datetime.now()
        try:
            datos = nucleo.nativo.turno_cerrar(
                str(ruta_db(self._turnos.ruta_archivo)),
                {
                    "declarado": declarado,
                    "usuario": usuario,
                    "permiso": permiso,
                    "notas": notas,
                    "ahora_fecha": momento.date().isoformat(),
                    "ahora_hora": momento.strftime("%H:%M:%S"),
                })
        except (ErrorValidacion, ValueError) as error:
            raise ErrorTurno(str(error)) from error
        return _turno_desde_nativo(datos)

    def historial(self, limite: int | None = 30) -> list[Turno]:
        return self._turnos.historial(limite)

    def sugerir_fondo(self) -> float:
        return float(nucleo.nativo.turno_sugerir_fondo(
            str(ruta_db(self._turnos.ruta_archivo))))
