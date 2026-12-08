
from __future__ import annotations

import re
from collections.abc import Callable
from html import escape
from typing import NamedTuple

from PyQt6 import QtCore, QtGui
from PyQt6.QtPrintSupport import QPrinter

from models.comercio import Comercio
from models.venta import Venta
from services.preferencias import papel_ticket
from services.ticket import PAPEL_58MM, PAPEL_80MM, PAPEL_A4, _lineas_ticket


class ErrorImpresion(Exception):
    pass


class _Especificacion(NamedTuple):
    ancho_mm: float
    alto_mm: float
    margen_mm: float
    caracteres: int
    base_pt: float
    titulo_pt: float


ESPECIFICACIONES: dict[str, _Especificacion] = {
    PAPEL_58MM: _Especificacion(58, 200, 4, 32, 8.5, 13),
    PAPEL_80MM: _Especificacion(80, 200, 5, 48, 9.5, 14),
    PAPEL_A4: _Especificacion(210, 297, 15, 64, 10.5, 18),
}
ESPECIFICACION_POR_DEFECTO = ESPECIFICACIONES[PAPEL_58MM]


def _especificacion(papel: str | None) -> _Especificacion:
    return ESPECIFICACIONES.get(papel or "", ESPECIFICACION_POR_DEFECTO)


def _impresora() -> QPrinter:
    impresora = QPrinter(QPrinter.PrinterMode.HighResolution)
    if not impresora.isValid():
        raise ErrorImpresion("No hay ninguna impresora configurada en el sistema.")
    return impresora


def _imprimir(html: str, pagina: Callable[[QPrinter], None] | None = None) -> None:
    impresora = _impresora()
    if pagina is not None:
        pagina(impresora)
    documento = QtGui.QTextDocument()
    documento.setHtml(html)
    documento.print(impresora)


def imprimir_ticket(venta: Venta, comercio: Comercio | None = None,
                    monto_recibido: float = 0.0, vuelto: float = 0.0,
                    identificador: str = "", medio_pago: str = "",
                    papel: str | None = None) -> None:
    especificacion = _especificacion(papel or papel_ticket())
    impresora = _impresora()
    impresora.setPageSize(QtGui.QPageSize(
        QtCore.QSizeF(especificacion.ancho_mm, especificacion.alto_mm),
        QtGui.QPageSize.Unit.Millimeter))
    impresora.setPageMargins(
        QtCore.QMarginsF(especificacion.margen_mm, especificacion.margen_mm,
                         especificacion.margen_mm, especificacion.margen_mm),
        QtGui.QPageLayout.Unit.Millimeter)
    lineas = _lineas_ticket(venta, comercio, monto_recibido, vuelto,
                            identificador, medio_pago,
                            ancho=especificacion.caracteres)
    documento = QtGui.QTextDocument()
    # Sin un tamaño de página, QTextDocument.print añade su propio margen de
    # 2 cm: en una térmica eso consume casi todo el ancho disponible.
    # Medir y paginar en el mismo dispositivo conserva la escala a cualquier DPI.
    documento.documentLayout().setPaintDevice(impresora)
    documento.setDocumentMargin(0)
    documento.setPageSize(QtCore.QSizeF(
        impresora.pageLayout().paintRectPixels(impresora.resolution()).size()))
    documento.setHtml(_html_ticket(lineas, especificacion))
    documento.print(impresora)


def _html_ticket(lineas: list[tuple[str, str]],
                 especificacion: _Especificacion = ESPECIFICACION_POR_DEFECTO) -> str:
    cuerpo = "".join(_html_linea(texto, estilo, especificacion)
                     for texto, estilo in lineas)
    return (f'<div style="font-family: monospace; font-size: {especificacion.base_pt}pt; '
            f'width: 100%;">{cuerpo}</div>')


def imprimir_codigo_anulacion(codigo: str, etiqueta: str = "") -> None:
    _imprimir(_html_codigo(codigo, etiqueta))


def _html_codigo(codigo: str, etiqueta: str) -> str:
    titulo = f"<p style='font-size: 14pt;'>{escape(etiqueta)}</p>" if etiqueta else ""
    return (
        "<div style='font-family: monospace; text-align: center;'>"
        + titulo
        + f"<p style='font-size: 44pt; font-weight: bold;'>{escape(codigo)}</p>"
        + "</div>"
    )


def _columnas(texto: str) -> tuple[str, str] | None:
    """Identifica el subtotal o importe final, incluso con un solo espacio."""
    coincidencia = re.search(r" +((?:-?\$ ?-?\d+\.\d{2}|SUBTOTAL))$", texto)
    if coincidencia is None:
        return None
    izquierda = texto[:coincidencia.start()].strip()
    # Un detalle largo puede tener el subtotal en la línea siguiente. El
    # precio unitario que sigue a «x» no es la columna del subtotal.
    if not izquierda or izquierda.endswith(" x"):
        return None
    return izquierda, coincidencia[1]


def _html_linea(texto: str, estilo: str,
                especificacion: _Especificacion = ESPECIFICACION_POR_DEFECTO) -> str:
    separador = texto.strip()
    if separador and set(separador) <= {"=", "-"}:
        borde = "1px solid black" if set(separador) == {"="} else "1px dotted black"
        return f"<hr style='border-top: {borde}; margin: 6px 0;'>"
    es_total = estilo == "total"
    columnas = _columnas(texto) if estilo in ("izq", "total") else None
    if columnas is not None:
        izquierda, derecha = (escape(parte) for parte in columnas)
        negrita = es_total
        if negrita:
            izquierda, derecha = f"<b>{izquierda}</b>", f"<b>{derecha}</b>"
        tamano = ""
        if es_total:
            tamano = f" font-size: {especificacion.titulo_pt}pt;"
        return (
            '<table width="100%" cellpadding="0" cellspacing="0" '
            f'style="margin: 1px 0;{tamano}">'
            f'<tr><td>{izquierda}</td><td align="right">{derecha}</td></tr></table>'
        )
    texto_html = escape(texto.strip())
    if len(texto) - len(texto.lstrip(" ")) >= 4:
        # Importe que quedó solo en su línea: va pegado a la derecha.
        return f"<p style='text-align:right; margin: 1px 0;'>{texto_html}</p>"
    margen = "margin: 1px 0;"
    if estilo == "titulo":
        return (f"<p style='text-align:center; {margen}'>"
                f"<b><span style='font-size:{especificacion.titulo_pt}pt;'>"
                f"{texto_html}</span></b></p>")
    if estilo == "subtitulo":
        return (f"<p style='text-align:center; letter-spacing: 2px; {margen}'>"
                f"<b>{texto_html}</b></p>")
    if estilo == "negrita":
        return f"<p style='text-align:left; {margen}'><b>{texto_html}</b></p>"
    if estilo == "centro":
        return f"<p style='text-align:center; {margen}'>{texto_html}</p>"
    return f"<p style='text-align:left; {margen}'>{texto_html}</p>"
