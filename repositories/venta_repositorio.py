from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

from config import DATA_DIR
from models.venta_registrada import PagoVenta, RenglonVenta, VentaRegistrada
from repositories.sqlite import a_iso, ruta_db
from utils import nucleo

logger = logging.getLogger(__name__)


def _venta_desde_nativo(datos: dict) -> VentaRegistrada:
    detalle = [RenglonVenta(*renglon) for renglon in datos["detalle"]]
    pagos = (tuple(PagoVenta(*pago) for pago in datos["pagos"])
             if datos["pagos_explicitos"] else ())
    return VentaRegistrada(
        date.fromisoformat(datos["fecha"]), datos["hora"], datos["total"],
        detalle, descuento_global=datos["descuento_global"],
        recargo=datos["recargo"], monto_recibido=datos["monto_recibido"],
        vuelto=datos["vuelto"], estado=datos["estado"],
        medio_pago=datos["medio_pago"], datos_pago=datos["datos_pago"],
        usuario=datos["usuario"], cliente=datos["cliente"],
        pagos=pagos, id_venta=datos["id"])


class VentaRepositorio:
    def __init__(self, ruta_archivo: str | Path = DATA_DIR / "ventas.csv") -> None:
        self._ruta_archivo = Path(ruta_archivo)
        self._errores_lectura: dict[str, dict[str, str]] = {}

    @property
    def ruta_archivo(self) -> Path:
        return self._ruta_archivo

    @property
    def columnas(self) -> tuple[str, ...]:
        return VentaRegistrada.COLUMNAS

    @property
    def errores_lectura(self) -> list[dict[str, str]]:
        return [dict(error) for error in self._errores_lectura.values()]

    def registrar_errores_lectura(self, errores: list[dict[str, str]]) -> None:
        for error in errores:
            self._errores_lectura[str(error["id"])] = dict(error)

    def inicializar(self) -> None:
        nucleo.nativo.db_inicializar(str(ruta_db(self._ruta_archivo)))

    def _aplicar_errores_nativos(self, errores: list[dict[str, str]]) -> None:
        if not errores:
            return
        self.registrar_errores_lectura(errores)
        for error in errores:
            logger.error(
                "No se pudo leer la venta %s %s (total %s): %s",
                error["fecha"], error["hora"], error["total"], error["motivo"])

    def listar(self) -> list[VentaRegistrada]:
        datos = nucleo.nativo.venta_repo_listar(
            str(ruta_db(self._ruta_archivo)))
        self._aplicar_errores_nativos(datos["errores"])
        return [_venta_desde_nativo(fila) for fila in datos["ventas"]]

    def listar_rango(self, desde: date, hasta: date) -> list[VentaRegistrada]:
        datos = nucleo.nativo.venta_repo_listar(
            str(ruta_db(self._ruta_archivo)),
            desde.isoformat(), hasta.isoformat())
        self._aplicar_errores_nativos(datos["errores"])
        return [_venta_desde_nativo(fila) for fila in datos["ventas"]]

    def agregar(self, venta: VentaRegistrada) -> int:
        datos = venta.to_dict()
        datos["fecha"] = a_iso(datos["fecha"])
        return int(nucleo.nativo.venta_repo_agregar(
            str(ruta_db(self._ruta_archivo)), datos))

    def buscar(self, identificador: int | str) -> VentaRegistrada | None:
        datos = nucleo.nativo.venta_repo_buscar(
            str(ruta_db(self._ruta_archivo)), str(identificador))
        self._aplicar_errores_nativos(datos["errores"])
        return _venta_desde_nativo(datos["venta"]) if datos["venta"] is not None else None

    def marcar_anulada(self, id_venta: int) -> None:
        nucleo.nativo.venta_repo_marcar_anulada(
            str(ruta_db(self._ruta_archivo)), int(id_venta))

    def actualizar(self, venta: VentaRegistrada) -> None:
        datos = venta.to_dict()
        datos["fecha"] = a_iso(datos["fecha"])
        nucleo.nativo.venta_repo_actualizar(
            str(ruta_db(self._ruta_archivo)), datos, venta.referencia)

    def del_dia(self, dia: date) -> list[VentaRegistrada]:
        datos = nucleo.nativo.venta_repo_listar(
            str(ruta_db(self._ruta_archivo)), None, None, dia.isoformat())
        self._aplicar_errores_nativos(datos["errores"])
        return [_venta_desde_nativo(fila) for fila in datos["ventas"]]
