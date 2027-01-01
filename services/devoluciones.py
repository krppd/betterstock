from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from sqlite3 import Error as ErrorSQLite
from typing import Any

from config import DATA_DIR
from repositories.codigo_repositorio import CodigoRepositorio
from repositories.sqlite import ruta_db
from services.excepciones import ErrorNegocio
from utils import nucleo


@dataclass
class ItemDevolucion:
    codigo_producto: str
    cantidad: float
    precio_unitario: float
    subtotal: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "codigo_producto": self.codigo_producto,
            "cantidad": self.cantidad,
            "precio_unitario": self.precio_unitario,
            "subtotal": self.subtotal,
        }


@dataclass
class Devolucion:
    id: int | None
    venta_id: int
    fecha: str
    hora: str
    usuario: str
    total: float
    anulada: bool
    motivo: str
    items: list[ItemDevolucion] = field(default_factory=list)

    def __int__(self) -> int:
        return self.id or 0


def cantidades_devueltas(
    venta_id: int | str,
    base: str | Path | None = None,
    conexion=None,
) -> dict[str, float]:
    """Suma las cantidades ya devueltas por producto para una venta activa."""
    if conexion is not None:
        raise ErrorNegocio("La operación nativa no comparte una transacción de Python.")
    return dict(nucleo.nativo.devolucion_cantidades_devueltas(
        str(ruta_db(base or DATA_DIR)), venta_id))


def _preparar_devolucion(
    items: list[Any] | dict[str, float],
    fecha: date | str | None,
    hora: str | None,
) -> tuple[list[Any], str, str]:
    if isinstance(items, dict):
        items = [{"codigo_producto": k, "cantidad": v} for k, v in items.items()]
    if items is None:
        items = []
    fecha_iso = (
        fecha.strftime("%Y-%m-%d")
        if isinstance(fecha, date)
        else (fecha or date.today().strftime("%Y-%m-%d"))
    )
    hora_str = hora or datetime.now().strftime("%H:%M:%S")
    return items, fecha_iso, hora_str


def _armar_devolucion(
    resultado: tuple[int, int, float, list[Any]],
    fecha_iso: str,
    hora_str: str,
    usuario: str,
    motivo: str,
) -> Devolucion:
    devolucion_id, id_numerico_venta, total_devolucion, procesados = resultado
    return Devolucion(
        id=devolucion_id,
        venta_id=id_numerico_venta,
        fecha=fecha_iso,
        hora=hora_str,
        usuario=usuario or "",
        total=total_devolucion,
        anulada=False,
        motivo=(motivo or "").strip(),
        items=[ItemDevolucion(*fila) for fila in procesados],
    )


def registrar_devolucion(
    venta_id: int | str,
    items: list[Any] | dict[str, float],
    usuario: str = "",
    motivo: str = "",
    base: str | Path | None = None,
    fecha: date | str | None = None,
    hora: str | None = None,
) -> Devolucion:
    """Registra una devolución parcial de una venta en UNA sola transacción.

    Restituye stock con movimientos 'Entrada' y motivo 'Devolución venta <id>'.
    La venta original queda intacta.
    """
    items, fecha_iso, hora_str = _preparar_devolucion(items, fecha, hora)
    try:
        resultado = nucleo.nativo.devolucion_registrar(
            str(ruta_db(base or DATA_DIR)),
            venta_id,
            items,
            fecha_iso,
            hora_str,
            usuario or "",
            motivo or "",
        )
    except ErrorSQLite as error:
        raise ErrorNegocio("No se pudo guardar la devolución.") from error
    return _armar_devolucion(resultado, fecha_iso, hora_str, usuario, motivo)


def registrar_con_codigo(
    venta_id: int | str,
    items: list[Any] | dict[str, float],
    usuario: str,
    motivo: str,
    codigo: str,
    base: str | Path | None = None,
    codigos: CodigoRepositorio | None = None,
) -> Devolucion:
    """Valida el código de supervisor y registra la devolución en una transacción."""
    del codigos
    items, fecha_iso, hora_str = _preparar_devolucion(items, None, None)
    try:
        _etiqueta, resultado = nucleo.nativo.devolucion_registrar_con_codigo(
            str(ruta_db(base or DATA_DIR)),
            (codigo or "").strip(),
            venta_id,
            items,
            fecha_iso,
            hora_str,
            usuario or "",
            motivo or "",
        )
    except ErrorSQLite as error:
        raise ErrorNegocio("No se pudo guardar la devolución.") from error
    return _armar_devolucion(resultado, fecha_iso, hora_str, usuario, motivo)


class ServicioDevoluciones:
    def __init__(
        self,
        base: str | Path | None = None,
        codigos: CodigoRepositorio | None = None,
    ) -> None:
        self._base = base
        self._codigos = codigos or CodigoRepositorio(ruta_db(base or DATA_DIR))

    def registrar_devolucion(
        self,
        venta_id: int | str,
        items: list[Any] | dict[str, float],
        usuario: str = "",
        motivo: str = "",
    ) -> Devolucion:
        return registrar_devolucion(
            venta_id, items, usuario=usuario, motivo=motivo, base=self._base
        )

    def registrar_con_codigo(
        self,
        venta_id: int | str,
        items: list[Any] | dict[str, float],
        usuario: str,
        motivo: str,
        codigo: str,
    ) -> Devolucion:
        return registrar_con_codigo(
            venta_id,
            items,
            usuario=usuario,
            motivo=motivo,
            codigo=codigo,
            base=self._base,
            codigos=self._codigos,
        )

    def codigo_valido(self, codigo: str) -> bool:
        return self._codigos.buscar_activo_por_codigo((codigo or "").strip()) is not None

    def cantidades_devueltas(self, venta_id: int | str) -> dict[str, float]:
        return cantidades_devueltas(venta_id, base=self._base)
