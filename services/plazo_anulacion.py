from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Protocol

from repositories.sqlite import ruta_db
from services.excepciones import ErrorValidacion
from utils import nucleo

LIMITE_HORAS = 24
MENSAJE_DIA_CERRADO = "Esta venta ya no se puede anular: el día está cerrado."
MENSAJE_PLAZO = "Esta venta ya no se puede anular: pasaron más de 24 horas."


class ConsultaCierres(Protocol):
    def ya_cerrado(self, dia) -> bool: ...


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

    def motivo_bloqueo(self, venta, base: Path | None = None) -> str:
        origen = base or getattr(self._cierres, "ruta_archivo", None)
        ruta = str(ruta_db(origen)) if origen is not None else None
        cerrado = self.dia_cerrado(venta.fecha) if ruta is None else None
        return nucleo.nativo.anulacion_motivo_bloqueo(
            ruta, venta.fecha.isoformat(), bool(venta.requiere_cuenta),
            datetime.now().date().isoformat(), cerrado, venta.id_venta)

    def verificar(self, venta) -> None:
        motivo = self.motivo_bloqueo(venta)
        if motivo:
            raise ErrorValidacion(motivo)
