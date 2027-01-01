from __future__ import annotations

from utils import nucleo

METODO_EFECTIVO = "efectivo"
METODO_DEBITO = "debito"
METODO_CREDITO = "credito"
METODO_MP = "mercadopago"
METODO_TRANSFERENCIA = "transferencia"
METODO_FIADO = "fiado"
METODO_MIXTO = "mixto"

MEDIOS: tuple[tuple[str, str], ...] = (
    ("Efectivo", METODO_EFECTIVO),
    ("Débito", METODO_DEBITO),
    ("Crédito", METODO_CREDITO),
    ("MercadoPago", METODO_MP),
    ("Transferencia", METODO_TRANSFERENCIA),
)

MEDIO_DESCONOCIDO = "desconocido"
AVISO_CUENTA = "Esta operación afecta una cuenta corriente. Usá BetterStock Mensual."


def nombre_de(codigo: str) -> str:
    if es_fiado(codigo):
        return "Fiado"
    if codigo == METODO_MIXTO:
        return "Mixto"
    for etiqueta, valor in MEDIOS:
        if valor == codigo:
            return etiqueta
    return MEDIO_DESCONOCIDO


def es_fiado(codigo: str) -> bool:
    return bool(nucleo.nativo.venta_es_fiado(codigo or ""))


def es_efectivo(codigo: str) -> bool:
    return bool(nucleo.nativo.venta_es_efectivo(codigo or ""))


def pedir_datos(codigo: str) -> tuple[str, bool]:
    if codigo == METODO_DEBITO:
        return "Últimos 4 dígitos de la tarjeta (opcional):", True
    if codigo == METODO_CREDITO:
        return "Últimos 4 dígitos de la tarjeta (opcional):", True
    if codigo == METODO_TRANSFERENCIA:
        return "Referencia o alias de la transferencia (opcional):", True
    return "", False


def descripcion_de(codigo: str, datos: str = "") -> str:
    nombre = nombre_de(codigo)
    return f"{nombre} — {datos}" if datos else nombre
