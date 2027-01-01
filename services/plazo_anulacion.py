from __future__ import annotations

from datetime import datetime, time
from typing import Protocol

from repositories.sqlite import ruta_db
from services.excepciones import ErrorValidacion
from utils import nucleo

LIMITE_HORAS = 24
MENSAJE_DIA_CERRADO = "Esta venta ya no se puede anular: el día está cerrado."
MENSAJE_PLAZO = "Esta venta ya no se puede anular: pasaron más de 24 horas."


class ConsultaCierres(Protocol):
    def ya_cerrado(self, dia) -> bool: ...


def _momento_de(venta) -> datetime:
    hora = str(venta.hora or "")
    try:
        momento_hora = datetime.strptime(hora, "%H:%M:%S").time()
    except ValueError:
        momento_hora = time(0, 0)
    return datetime.combine(venta.fecha, momento_hora)


class PlazoAnulacion:
    def __init__(self, cierres: ConsultaCierres | None = None) -> None:
        self._cierres = cierres

    def dia_cerrado(self, dia) -> bool:
        if self._cierres is None:
            return False
        return bool(self._cierres.ya_cerrado(dia))

    def fuera_de_plazo(self, venta) -> bool:
        return bool(nucleo.nativo.anulacion_fuera_de_plazo(
            venta.fecha.isoformat(), datetime.now().date().isoformat()))

    def motivo_bloqueo(self, venta) -> str:
        ruta = None
        cerrado = None
        if self._cierres is not None:
            cerrado = self.dia_cerrado(venta.fecha)
            ruta_archivo = getattr(self._cierres, "ruta_archivo", None)
            if ruta_archivo is not None:
                ruta = str(ruta_db(ruta_archivo))
        return nucleo.nativo.anulacion_motivo_bloqueo(
            ruta, venta.fecha.isoformat(), bool(venta.requiere_cuenta),
            datetime.now().date().isoformat(), cerrado)

    def verificar(self, venta) -> None:
        motivo = self.motivo_bloqueo(venta)
        if motivo:
            raise ErrorValidacion(motivo)
