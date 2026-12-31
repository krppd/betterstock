from __future__ import annotations

import logging
import sqlite3
from contextlib import closing, nullcontext
from datetime import date, datetime
from pathlib import Path

from config import DATA_DIR
from models.medio_pago import AVISO_CUENTA
from models.venta_registrada import VentaRegistrada, leer_pagos, requiere_cuenta
from repositories.sqlite import a_iso, conectar, ruta_db, transaccion_escritura

logger = logging.getLogger(__name__)


def _texto(valor):
    if isinstance(valor, bytes):
        return valor.decode("utf-8")
    return valor


def _texto_error(valor):
    if isinstance(valor, bytes):
        return valor.decode("utf-8", "replace")
    return valor


def _fecha(texto: str) -> date:
    if len(texto) == 10 and texto[4] == "-" and texto[7] == "-":
        return date.fromisoformat(texto)
    return datetime.strptime(texto, "%Y-%m-%d").date()


_COLUMNAS = (
    "fecha, hora, total, detalle, descuento_global, recargo, monto_recibido,"
    " vuelto, estado, medio_pago, datos_pago, usuario, cliente, pagos"
)

_COLUMNAS_VALORES = _COLUMNAS

_SELECCION = f"id, {_COLUMNAS}"


def fila_venta(conexion: sqlite3.Connection, identificador: int | str) -> sqlite3.Row | None:
    texto = str(identificador).strip()
    if texto.isdigit():
        return conexion.execute(
            f"SELECT {_SELECCION} FROM ventas WHERE id = ?", (texto,)).fetchone()
    fecha, separador, hora = texto.partition(" ")
    if not separador:
        return None
    filas = conexion.execute(
        f"SELECT {_SELECCION} FROM ventas WHERE fecha = ? AND hora = ? ORDER BY id LIMIT 2",
        (fecha, hora)).fetchall()
    if len(filas) > 1 and conexion.in_transaction:
        raise ValueError("Hay varias ventas con esa hora. Elegí el ticket en el historial.")
    return filas[0] if filas else None


def _valores(venta: VentaRegistrada) -> tuple:
    datos = venta.to_dict()
    datos["fecha"] = a_iso(datos["fecha"])
    return tuple(datos[columna] for columna in VentaRegistrada.COLUMNAS)


def validar_modificacion(fila: sqlite3.Row) -> None:
    if requiere_cuenta(fila["medio_pago"], leer_pagos(fila["pagos"])):
        raise ValueError(AVISO_CUENTA)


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

    def inicializar(self) -> None:
        conexion = conectar(ruta_db(self._ruta_archivo))
        conexion.close()

    def _leer_filas(self, filas) -> list[VentaRegistrada]:
        ventas: list[VentaRegistrada] = []
        for fila in filas:
            fecha = _fecha(_texto(fila["fecha"]))
            try:
                datos = {clave: _texto(fila[clave]) for clave in fila.keys()}
                ventas.append(VentaRegistrada.desde_campos(fecha, datos))
            except ValueError as error:
                clave = str(fila["id"])
                self._errores_lectura[clave] = {
                    "id": clave,
                    "fecha": fecha.strftime("%d/%m/%Y"),
                    "hora": str(_texto_error(fila["hora"]) or ""),
                    "total": str(_texto_error(fila["total"])) if fila["total"] is not None else "",
                    "detalle": _texto_error(fila["detalle"]) or "",
                    "motivo": str(error),
                }
                logger.error(
                    "No se pudo leer la venta %s %s (total %s): %s",
                    fecha, fila["hora"], fila["total"], error,
                )
        return ventas

    def listar(self) -> list[VentaRegistrada]:
        conexion = conectar(ruta_db(self._ruta_archivo))
        try:
            filas = conexion.execute(
                f"SELECT {_SELECCION} FROM ventas ORDER BY id"
            ).fetchall()
        finally:
            conexion.close()
        return self._leer_filas(filas)

    def listar_rango(self, desde: date, hasta: date, *,
                     conexion: sqlite3.Connection | None = None) -> list[VentaRegistrada]:
        with (nullcontext(conexion) if conexion is not None else closing(conectar(self._ruta_archivo))) as db:
            filas = db.execute(
                f"SELECT {_SELECCION} FROM ventas"
                " WHERE fecha BETWEEN ? AND ? ORDER BY id",
                (desde.isoformat(), hasta.isoformat()),
            ).fetchall()
        return self._leer_filas(filas)

    def agregar(self, venta: VentaRegistrada, *, conexion: sqlite3.Connection | None = None) -> int:
        with transaccion_escritura(self._ruta_archivo, conexion) as db:
            cursor = db.execute(
                f"INSERT INTO ventas({_COLUMNAS_VALORES})"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                _valores(venta),
            )
            if cursor.rowcount != 1:
                raise sqlite3.IntegrityError("No se registró la venta.")
            return cursor.lastrowid

    def buscar(self, identificador: int | str, *,
               conexion: sqlite3.Connection | None = None) -> VentaRegistrada | None:
        with (nullcontext(conexion) if conexion is not None else closing(conectar(self._ruta_archivo))) as db:
            fila = fila_venta(db, identificador)
        if fila is None:
            return None
        ventas = self._leer_filas([fila])
        return ventas[0] if ventas else None

    def marcar_anulada(self, id_venta: int, *, conexion: sqlite3.Connection) -> None:
        fila = fila_venta(conexion, id_venta)
        if fila is None:
            raise ValueError("No se encontró la venta indicada.")
        validar_modificacion(fila)
        cursor = conexion.execute(
            "UPDATE ventas SET estado = 'anulada' WHERE id = ? AND estado != 'anulada'",
            (id_venta,))
        if cursor.rowcount != 1:
            raise sqlite3.IntegrityError("No se pudo anular la venta.")

    def actualizar(self, venta: VentaRegistrada) -> None:
        if venta.requiere_cuenta:
            raise ValueError(AVISO_CUENTA)
        with transaccion_escritura(self._ruta_archivo) as conexion:
            fila = fila_venta(conexion, venta.referencia)
            if fila is None:
                self.agregar(venta, conexion=conexion)
                return
            validar_modificacion(fila)
            conexion.execute(
                "UPDATE ventas SET fecha=?, hora=?, total=?, detalle=?,"
                " descuento_global=?, recargo=?, monto_recibido=?, vuelto=?,"
                " estado=?, medio_pago=?, datos_pago=?, usuario=?, cliente=?,"
                " pagos=? WHERE id=?",
                (*_valores(venta), fila["id"]),
            )

    def del_dia(self, dia: date) -> list[VentaRegistrada]:
        conexion = conectar(ruta_db(self._ruta_archivo))
        try:
            filas = conexion.execute(
                f"SELECT {_SELECCION} FROM ventas"
                " WHERE fecha = ? ORDER BY hora DESC",
                (a_iso(dia.strftime("%d/%m/%Y")),),
            ).fetchall()
        finally:
            conexion.close()
        return self._leer_filas(filas)
