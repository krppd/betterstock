from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from models.caja_movimiento import CajaMovimiento
from repositories.caja_movimiento_repositorio import CajaMovimientoRepositorio
from repositories.sqlite import ruta_db
from services.excepciones import ErrorValidacion
from utils import nucleo

if TYPE_CHECKING:
    from models.turno import IntervaloTurno, Turno


class ErrorCaja(ErrorValidacion):
    pass


class ServicioCaja:
    def __init__(
        self,
        repositorio: CajaMovimientoRepositorio,
        cierres=None,
        turnos=None,
        codigos=None,
        gestor_anulaciones=None,
    ) -> None:
        self._repositorio = repositorio
        self._cierres = cierres
        self._turnos = turnos
        self._codigos = codigos
        self._gestor_anulaciones = gestor_anulaciones

    def inicializar(self) -> None:
        self._repositorio.inicializar()

    def listar(self) -> list[CajaMovimiento]:
        return self._repositorio.listar()

    def listar_del_dia(self, dia: date | None = None) -> list[CajaMovimiento]:
        dia_consulta = dia if dia is not None else date.today()
        return self._repositorio.listar_del_dia(dia_consulta)

    def listar_del_turno(self, turno: Turno | None = None) -> list[CajaMovimiento]:
        if turno is None and self._turnos is not None:
            turno = self._turnos.abierto()
        if turno is None:
            return []
        return self.listar_intervalo(turno.intervalo(datetime.now()))

    def listar_intervalo(self, intervalo: IntervaloTurno) -> list[CajaMovimiento]:
        return self._repositorio.listar_intervalo(intervalo)

    def registrar(
        self,
        tipo: str,
        concepto: str,
        importe: float,
        categoria: str = "",
        usuario: str = "",
        fecha: date | None = None,
        hora: str | None = None,
        turno: Turno | None = None,
    ) -> CajaMovimiento:
        dia_registro = fecha if fecha is not None else date.today()
        hora_registro = hora if hora is not None else datetime.now().strftime("%H:%M:%S")
        try:
            datos = nucleo.nativo.caja_registrar(
                str(ruta_db(self._repositorio.ruta_archivo)),
                {
                    "fecha_iso": dia_registro.isoformat(),
                    "hora": hora_registro,
                    "tipo": tipo,
                    "concepto": concepto,
                    "importe": importe,
                    "categoria": categoria,
                    "usuario": usuario,
                    "id_turno": turno.id_turno if turno is not None else None,
                    "turno_cerrado": turno is not None and turno.cerrado,
                })
        except ErrorValidacion as error:
            raise ErrorCaja(str(error)) from error
        return CajaMovimiento(
            fecha=dia_registro,
            hora=datos["hora"],
            tipo=datos["tipo"],
            concepto=datos["concepto"],
            importe=datos["importe"],
            categoria=datos["categoria"],
            usuario=datos["usuario"],
            id_movimiento=datos["id_movimiento"],
        )

    def anular(
        self,
        id_movimiento: int,
        codigo: str,
        motivo: str,
        anulado_por: str = "",
        turno: Turno | None = None,
    ) -> CajaMovimiento:
        validar_codigo = self._codigos is not None or self._gestor_anulaciones is not None
        revisar_turnos = self._turnos is not None
        try:
            datos = nucleo.nativo.caja_anular(
                str(ruta_db(self._repositorio.ruta_archivo)),
                {
                    "id_movimiento": int(id_movimiento),
                    "codigo": codigo or "",
                    "motivo": motivo or "",
                    "anulado_por": anulado_por or "",
                    "id_turno": turno.id_turno if turno is not None else None,
                    "turno_cerrado": turno is not None and turno.cerrado,
                    "validar_codigo": validar_codigo,
                    "revisar_turnos": revisar_turnos,
                })
        except ErrorValidacion as error:
            raise ErrorCaja(str(error)) from error
        return CajaMovimiento(
            fecha=date.fromisoformat(datos["fecha"]),
            hora=datos["hora"],
            tipo=datos["tipo"],
            concepto=datos["concepto"],
            importe=datos["importe"],
            categoria=datos["categoria"],
            usuario=datos["usuario"],
            anulado=True,
            anulado_por=datos["anulado_por"],
            motivo_anulacion=datos["motivo_anulacion"],
            id_movimiento=datos["id_movimiento"],
        )

    def eliminar(self, id_movimiento: int) -> None:
        raise ErrorCaja("No se pueden borrar movimientos de caja.")
