from __future__ import annotations

import sys
import warnings
from datetime import date, datetime
from pathlib import Path
import logging

from models.cierre import Cierre, CierreRegistrado
from repositories.cierre_repositorio import CierreRepositorio
from services import arqueo
from services.backup import ServicioBackup
from services.estadisticas_ventas import EstadisticasVentas
from services.excepciones import ErrorValidacion
from repositories.sqlite import ruta_db
from utils import nucleo


logger = logging.getLogger(__name__)


class ErrorCierre(ValueError):
    pass


class ServicioCierre:

    CANTIDAD_BACKUPS = 15

    def __init__(self, estadisticas: EstadisticasVentas, cierres: CierreRepositorio,
                 backup: ServicioBackup | None = None,
                 caja=None) -> None:
        self._estadisticas = estadisticas
        self._cierres = cierres
        self._backup = backup if backup is not None else ServicioBackup()
        self._caja = caja
        self.ultimo_backup: Path | None = None

    @property
    def caja(self):
        return self._caja

    @caja.setter
    def caja(self, valor):
        self._caja = valor

    def inicializar(self) -> None:
        self._cierres.inicializar()

    def ya_cerrado(self, dia: date) -> bool:
        return nucleo.nativo.cierre_ya_cerrado(
            str(ruta_db(self._cierres.ruta_archivo)), dia.isoformat())

    def arqueo(self, dia: date) -> Cierre:
        try:
            datos = nucleo.nativo.arqueo_periodo(
                str(ruta_db(self._cierres.ruta_archivo)),
                dia.isoformat(), dia.isoformat(), None, False)
        except ErrorValidacion as error:
            raise ErrorCierre(str(error)) from error
        if datos["advertencia"]:
            logger.warning(
                "No se pudieron leer las devoluciones para el arqueo: %s",
                datos["advertencia"])
        resumen = arqueo.resumen_nativo(datos)
        return Cierre(
            fecha=dia,
            esperado_por_medio=resumen.medios,
            efectivo_declarado=resumen.medios.efectivo,
            cantidad_ventas=datos["cantidad_ventas"],
            ventas_efectivo=resumen.ventas_efectivo,
            egresos=resumen.egresos,
            ingresos=resumen.ingresos,
            devoluciones_total=resumen.devoluciones,
        )

    def cerrar(self, dia: date, efectivo_declarado: float, notas: str = "",
               usuario: str = "") -> CierreRegistrado:
        try:
            datos = nucleo.nativo.cierre_registrar(
                str(ruta_db(self._cierres.ruta_archivo)),
                dia.isoformat(), efectivo_declarado, notas, usuario,
                datetime.now().strftime("%H:%M:%S"))
        except (ErrorValidacion, ValueError) as error:
            raise ErrorCierre(str(error)) from error
        registro = CierreRegistrado(
            dia, datos["hora"], datos["cantidad_ventas"],
            datos["total_esperado"], datos["efectivo_esperado"],
            datos["declarado"], datos["diferencia"], datos["sobrante"],
            datos["faltante"], datos["notas"], datos["medios"],
            datos["usuario"])
        self.ultimo_backup = self._guardar_backup()
        return registro

    def _guardar_backup(self) -> Path | None:
        try:
            archivo = self._backup.generar()
            self._backup.rotar(self.CANTIDAD_BACKUPS)
            return archivo
        except Exception as error:
            mensaje = f"No se pudo guardar la copia de seguridad del cierre: {error}"
            warnings.warn(mensaje, RuntimeWarning, stacklevel=2)
            print(mensaje, file=sys.stderr)
            return None

    def historial(self) -> list[CierreRegistrado]:
        return self._cierres.listar()

    def total_backups(self) -> int:
        try:
            return self._backup.total()
        except OSError:
            return 0
