from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel

from scripts.verificar_contraste import contraste
from ui.tema import color_tema
from ui.widgets.toast.aviso import tokens_variante
from ui.widgets.toast.cola import Fila
from ui.widgets.toast.contenido import ContenidoAviso

def _etiquetas(contenido: ContenidoAviso) -> list[QLabel]:
    return contenido._contenedor.findChildren(QLabel)

def test_dibuja_intro_y_filas(aplicacion_global) -> None:
    contenido = ContenidoAviso(
        "Sin stock o en el mínimo:",
        [Fila("Yerba", "stock 0", True), Fila("Azúcar", "stock 2")],
    )
    QTest.qWait(20)

    assert contenido._intro.text() == "Sin stock o en el mínimo:"
    assert not contenido._intro.isHidden()
    assert [
        n.text() for n in _etiquetas(contenido) if not n.text().startswith("•")
    ] == ["Yerba", "stock 0", "Azúcar", "stock 2"]

@pytest.mark.parametrize("oscuro", [False, True])
def test_la_insignia_critica_contrasta_con_el_aviso(aplicacion_global, monkeypatch, oscuro) -> None:
    monkeypatch.setattr("ui.tema._tema_oscuro", lambda: oscuro)
    contenido = ContenidoAviso("", [Fila("Agotado", "stock 0", True), Fila("Casi", "stock 4")])
    QTest.qWait(20)

    badges = [n for n in _etiquetas(contenido) if n.text().startswith("stock")]
    fondo, texto = color_tema("rojo_texto"), color_tema("superficie")
    assert f"background-color: {fondo}; color: {texto};" in badges[0].styleSheet()
    assert contraste(QColor(texto).name(), fondo) >= 4.5
    assert contraste(fondo, tokens_variante("warning", oscuro=oscuro)["bg"]) >= 3.0
    assert color_tema("fondo_insignia") in badges[1].styleSheet()

def test_sin_badge_solo_muestra_el_nombre(aplicacion_global) -> None:
    contenido = ContenidoAviso("", [Fila("+7 más")])
    QTest.qWait(20)

    textos = [n.text() for n in _etiquetas(contenido)]
    assert "+7 más" in textos
    assert len(textos) == 2

def test_la_insignia_tactil_reserva_el_ancho_que_qt_dibuja(aplicacion_global, monkeypatch) -> None:
    monkeypatch.setattr("ui.widgets.toast.contenido.escala_activa", lambda: 1.5)
    texto = "stock 0, mínimo 6"
    contenido = ContenidoAviso("", [Fila("Producto de muestra", texto, True)])
    contenido.distribuir(540, 400)
    badge = contenido.findChild(QLabel, "badgeFila")
    assert badge is not None and badge.text() == texto
    assert badge.width() >= badge.sizeHint().width()

def test_sin_intro_ni_filas_queda_vacio(aplicacion_global) -> None:
    contenido = ContenidoAviso()
    QTest.qWait(20)

    assert contenido._intro.isHidden()
    assert contenido._contenedor.isHidden()

def test_actualizar_reemplaza_las_filas(aplicacion_global) -> None:
    contenido = ContenidoAviso("", [Fila("Vieja")])
    QTest.qWait(20)
    contenido.actualizar(filas=[Fila("Nueva"), Fila("Otra")])
    QTest.qWait(20)

    textos = [n.text() for n in _etiquetas(contenido)]
    assert "Nueva" in textos
    assert "Otra" in textos
    assert "Vieja" not in textos


def test_resumen_combina_datos_omitidos_con_filas_ocultas(aplicacion_global) -> None:
    contenido = ContenidoAviso("", [Fila(str(i)) for i in range(5)], filas_omitidas=95)
    contenido.distribuir(300, 400)
    assert contenido._resumen.text() == "+95 más"
    assert not contenido._resumen.isHidden()
    contenido.distribuir(300, 80)
    visibles = sum(not r.isHidden() for r in contenido._renglones)
    assert 0 < visibles < 5
    assert contenido._resumen.text() == f"+{100 - visibles} más"
    contenido.actualizar(filas=[Fila("+95 más")], filas_omitidas=0)
    contenido.distribuir(300, 400)
    assert contenido._resumen.isHidden()
