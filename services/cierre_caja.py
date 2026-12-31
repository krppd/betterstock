
from __future__ import annotations

import sys
import warnings
from datetime import date
from pathlib import Path

from models.cierre import Cierre, CierreRegistrado
from repositories.cierre_repositorio import CierreRepositorio
from services import arqueo
from services.backup import ServicioBackup
from services.estadisticas_ventas import EstadisticasVentas
from utils.formato import diferencia as diferencia_montos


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
        return self._cierres.ya_cerrado(dia)

    def arqueo(self, dia: date) -> Cierre:
        ventas = [v for v in self._estadisticas.ventas_del_dia(dia) if not v.anulada]
        movimientos = self._caja.listar_del_dia(dia) if self._caja else []
        devoluciones = arqueo.devoluciones(self._cierres.ruta_archivo, dia, dia)
        resumen = arqueo.calcular(ventas, movimientos, devoluciones)
        return Cierre(
            fecha=dia,
            esperado_por_medio=resumen.medios,
            efectivo_declarado=resumen.medios.efectivo,
            cantidad_ventas=len(ventas),
            ventas_efectivo=resumen.ventas_efectivo,
            egresos=resumen.egresos,
            ingresos=resumen.ingresos,
            devoluciones_total=resumen.devoluciones,
        )

    def cerrar(self, dia: date, efectivo_declarado: float, notas: str = "",
               usuario: str = "") -> CierreRegistrado:
        if self._cierres.ya_cerrado(dia):
            raise ErrorCierre("Ese día ya tiene un cierre guardado.")

        base = self.arqueo(dia)
        diferencia = float(diferencia_montos(efectivo_declarado, base.esperado_por_medio.efectivo))
        cierre = Cierre(
            fecha=dia,
            esperado_por_medio=base.esperado_por_medio,
            efectivo_declarado=efectivo_declarado,
            sobrante=max(diferencia, 0.0),
            faltante=max(-diferencia, 0.0),
            diferencia=diferencia,
            notas=notas.strip(),
            cantidad_ventas=base.cantidad_ventas,
        )
        registro = CierreRegistrado.desde_cierre(cierre, usuario)
        self._cierres.agregar(registro)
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
