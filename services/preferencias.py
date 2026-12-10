from __future__ import annotations

import json
import math
import os
from pathlib import Path

from config import DATA_DIR

ARCHIVO_PREFERENCIAS: Path = DATA_DIR / "preferencias.json"
CLAVE_MODO_TACTIL = "modo_tactil"
CLAVE_MODO_OSCURO = "modo_oscuro"
CLAVE_REDUCIR_ANIMACIONES = "reducir_animaciones"
CLAVE_MOSTRAR_RELOJ = "mostrar_reloj"
CLAVE_POSICION_MENU = "posicion_menu"
CLAVE_FOTOS_EN_LINEA = "fotos_en_linea"
CLAVE_PAPEL_TICKET = "papel_ticket"
CLAVE_NOTIFICACIONES_NATIVAS = "notificaciones_nativas"
CLAVE_SECTOR_NOTIFICACIONES = "sector_notificaciones_barra"
SECTOR_NOTIFICACIONES_ICONO = "icono"
SECTOR_NOTIFICACIONES_TEXTO = "texto"
SECTOR_NOTIFICACIONES_OCULTO = "oculto"
SECTORES_NOTIFICACIONES = (
    SECTOR_NOTIFICACIONES_ICONO,
    SECTOR_NOTIFICACIONES_TEXTO,
    SECTOR_NOTIFICACIONES_OCULTO,
)
PAPEL_TICKET_58MM = "58mm"
PAPEL_TICKET_80MM = "80mm"
PAPEL_TICKET_A4 = "a4"
PAPELES_TICKET = (PAPEL_TICKET_58MM, PAPEL_TICKET_80MM, PAPEL_TICKET_A4)
PAPEL_TICKET_POR_DEFECTO = PAPEL_TICKET_58MM
POSICION_IZQUIERDA = "izquierda"
POSICION_DERECHA = "derecha"
ESCALA_NORMAL = 1.0
ESCALA_TACTIL = 1.5


def _ruta(ruta: Path | None = None) -> Path:
    return Path(ruta) if ruta is not None else ARCHIVO_PREFERENCIAS


def leer(ruta: Path | None = None) -> dict:
    try:
        datos = json.loads(_ruta(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def guardar(datos: dict, ruta: Path | None = None) -> bool:
    destino = _ruta(ruta)
    temporal = destino.with_name(destino.name + ".tmp")
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporal.write_text(  # NOSONAR
            json.dumps(datos, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        os.replace(temporal, destino)
    except OSError:
        try:
            temporal.unlink(missing_ok=True)
        except OSError:
            pass
        return False
    return True


def modo_tactil(ruta: Path | None = None) -> bool:
    return bool(leer(ruta).get(CLAVE_MODO_TACTIL, False))


def guardar_modo_tactil(activo: bool, ruta: Path | None = None) -> bool:
    datos = leer(ruta)
    datos[CLAVE_MODO_TACTIL] = bool(activo)
    return guardar(datos, ruta)


def modo_oscuro(ruta: Path | None = None) -> bool:
    return bool(leer(ruta).get(CLAVE_MODO_OSCURO, False))


def guardar_modo_oscuro(activo: bool, ruta: Path | None = None) -> bool:
    datos = leer(ruta)
    datos[CLAVE_MODO_OSCURO] = bool(activo)
    return guardar(datos, ruta)


def reducir_animaciones(ruta: Path | None = None) -> bool:
    return leer(ruta).get(CLAVE_REDUCIR_ANIMACIONES, False) is True


def guardar_reducir_animaciones(activo: bool, ruta: Path | None = None) -> bool:
    datos = leer(ruta)
    datos[CLAVE_REDUCIR_ANIMACIONES] = bool(activo)
    return guardar(datos, ruta)


def mostrar_reloj(ruta: Path | None = None) -> bool:
    return bool(leer(ruta).get(CLAVE_MOSTRAR_RELOJ, True))


def guardar_mostrar_reloj(activo: bool, ruta: Path | None = None) -> bool:
    datos = leer(ruta)
    datos[CLAVE_MOSTRAR_RELOJ] = bool(activo)
    return guardar(datos, ruta)


def fotos_en_linea(ruta: Path | None = None) -> bool:
    return bool(leer(ruta).get(CLAVE_FOTOS_EN_LINEA, False))


def guardar_fotos_en_linea(activo: bool, ruta: Path | None = None) -> bool:
    datos = leer(ruta)
    datos[CLAVE_FOTOS_EN_LINEA] = bool(activo)
    return guardar(datos, ruta)


def notificaciones_nativas(ruta: Path | None = None) -> bool:
    return bool(leer(ruta).get(CLAVE_NOTIFICACIONES_NATIVAS, False))


def guardar_notificaciones_nativas(activo: bool, ruta: Path | None = None) -> bool:
    datos = leer(ruta)
    datos[CLAVE_NOTIFICACIONES_NATIVAS] = bool(activo)
    return guardar(datos, ruta)


def sector_notificaciones_barra(ruta: Path | None = None) -> str:
    valor = str(leer(ruta).get(CLAVE_SECTOR_NOTIFICACIONES, ""))
    return valor if valor in SECTORES_NOTIFICACIONES else SECTOR_NOTIFICACIONES_ICONO


def guardar_sector_notificaciones_barra(valor: str, ruta: Path | None = None) -> bool:
    if valor not in SECTORES_NOTIFICACIONES:
        raise ValueError(f"Sector de notificaciones invalido: {valor!r}.")
    datos = leer(ruta)
    datos[CLAVE_SECTOR_NOTIFICACIONES] = valor
    return guardar(datos, ruta)


def papel_ticket(ruta: Path | None = None) -> str:
    valor = str(leer(ruta).get(CLAVE_PAPEL_TICKET, ""))
    return valor if valor in PAPELES_TICKET else PAPEL_TICKET_POR_DEFECTO


def guardar_papel_ticket(valor: str, ruta: Path | None = None) -> bool:
    if valor not in PAPELES_TICKET:
        raise ValueError(f"Papel de ticket desconocido: {valor!r}.")
    datos = leer(ruta)
    datos[CLAVE_PAPEL_TICKET] = valor
    return guardar(datos, ruta)


def escala_modo_tactil(ruta: Path | None = None) -> float:
    return ESCALA_TACTIL if modo_tactil(ruta) else ESCALA_NORMAL


def posicion_menu(ruta: Path | None = None) -> str:
    valor = str(leer(ruta).get(CLAVE_POSICION_MENU, POSICION_IZQUIERDA))
    return POSICION_DERECHA if valor == POSICION_DERECHA else POSICION_IZQUIERDA


def guardar_posicion_menu(posicion: str, ruta: Path | None = None) -> bool:
    datos = leer(ruta)
    datos[CLAVE_POSICION_MENU] = POSICION_DERECHA if posicion == POSICION_DERECHA else POSICION_IZQUIERDA
    return guardar(datos, ruta)


def _recortar(valor, maximo: float) -> float:
    """Lee un número de un JSON que puede haber editado cualquiera: basura a 0."""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(numero):
        return 0.0
    return round(min(max(numero, 0.0), maximo), 2)


def _validar(valor, maximo: float, etiqueta: str) -> float:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        raise ValueError(f"{etiqueta} no es un número válido.") from None
    if not 0 <= numero <= maximo:
        raise ValueError(f"{etiqueta} tiene que estar entre 0 y {maximo:g}.")
    return round(numero, 2)
