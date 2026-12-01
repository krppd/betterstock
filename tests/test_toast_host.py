from __future__ import annotations

import math

import pytest
from PyQt6 import sip
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from ui.widgets.toast import TOAST_POSITIONS, ContenidoAviso, Fila, HostAvisos

@pytest.fixture
def padre(aplicacion_global):
    widget = QWidget()
    widget.resize(900, 650)
    widget.show()
    QTest.qWait(20)
    yield widget
    widget.close()
    widget.deleteLater()
    QTest.qWait(20)

@pytest.fixture
def host(padre):
    instancia = HostAvisos(padre)
    yield instancia
    instancia.cerrar()
    QTest.qWait(20)

def test_ocho_posiciones_coordenadas_correctas(host, padre) -> None:
    por_pos = {}
    for pos in TOAST_POSITIONS:
        tid = host.mostrar(f"en {pos}", posicion=pos, duracion=0)
        por_pos[pos] = next(a for a in host.avisos if a is host._avisos[tid])
    QTest.qWait(560)

    for pos, av in por_pos.items():
        if pos.endswith("left"):
            assert av.x() == host.MARGEN
        elif pos.endswith("right"):
            assert av.x() + av.width() == padre.width() - host.MARGEN
        else:
            esperado_x = (padre.width() - av.width()) // 2
            assert abs(av.x() - esperado_x) <= 1

        if pos.startswith("top"):
            assert av.y() == host.MARGEN
        elif pos.startswith("bottom"):
            assert av.y() + av.height() == padre.height() - host.MARGEN
        else:
            assert av.y() == padre.height() // 2

def test_stack_colapsado_escala_real_y_visibilidad(host) -> None:
    host.mostrar("1", duracion=0)
    host.mostrar("2", duracion=0)
    host.mostrar("3", duracion=0)
    host.mostrar("4", duracion=0)
    QTest.qWait(650)

    items = host.itemsAt("top-center")
    assert len(items) == 4
    avisos_orden = [host._avisos[it.id] for it in items]

    assert avisos_orden[0].mask().isEmpty()
    assert avisos_orden[1].mask().isEmpty()
    assert math.isclose(avisos_orden[0]._estado_transform["scale"], 1.0, abs_tol=1e-2)
    assert math.isclose(avisos_orden[1]._estado_transform["scale"], 0.95, abs_tol=2e-2)
    assert math.isclose(avisos_orden[2]._estado_transform["scale"], 0.90, abs_tol=2e-2)
    assert avisos_orden[0].y() < avisos_orden[1].y() < avisos_orden[2].y()
    assert avisos_orden[3]._estado_transform["opacity"] == 0.0
    assert avisos_orden[3].testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

def test_hover_expande_fan_out_y_collapse_delay_cierra(padre) -> None:
    host = HostAvisos(
        padre,
        options={"collapseDelay": 60, "expandDuration": 0.12, "enterDuration": 0.1},
    )
    id1 = host.mostrar("viejo", duracion=5000)
    id2 = host.mostrar("medio", duracion=5000)
    id3 = host.mostrar("nuevo", duracion=5000)
    QTest.qWait(160)

    av_nuevo = host._avisos[id3]
    av_medio = host._avisos[id2]
    av_viejo = host._avisos[id1]
    y_colapsado_viejo = av_viejo.y()

    host.onPointerEnter("top-center", id3)
    assert host.isExpanded("top-center") is True
    QTest.qWait(220)

    assert av_viejo.y() > y_colapsado_viejo
    assert av_viejo.y() > av_medio.y() > av_nuevo.y()
    assert math.isclose(av_viejo._estado_transform["scale"], 1.0, abs_tol=1e-2)

    host.onPointerLeave("top-center", id3)
    QTest.qWait(20)
    host.onPointerEnter("top-center", id2)
    QTest.qWait(80)
    assert host.isExpanded("top-center") is True

    host.onPointerLeave("top-center", id2)
    QTest.qWait(120)
    assert host.isExpanded("top-center") is False

    host.cerrar()

def test_se_oculta_solo_y_se_elimina(host) -> None:
    host.mostrar("efímero", duracion=100)
    aviso = host.avisos[0]
    QTest.qWait(650)

    assert host.avisos == []
    assert sip.isdeleted(aviso)

def test_dedupe_por_key_actualiza_mismo_widget(host) -> None:
    primero = host.mostrar("uno", key="stock", duracion=5000)
    aviso = host.avisos[0]
    QTest.qWait(40)

    segundo = host.mostrar("dos", key="stock", duracion=5000)
    QTest.qWait(100)

    assert primero == segundo
    assert len(host.avisos) == 1
    assert host.avisos[0] is aviso
    assert aviso._cuerpo.text() == "dos"

def test_duracion_cero_muestra_cerrar_y_descarta_al_click(host) -> None:
    host.mostrar("fijo", duracion=0)
    QTest.qWait(560)
    aviso = host.avisos[0]

    assert aviso._cerrar.isVisible()
    QTest.mouseClick(aviso._cerrar, Qt.MouseButton.LeftButton)
    QTest.qWait(420)
    assert host.avisos == []
    assert sip.isdeleted(aviso)

def test_hover_cierra_con_boton_x_y_titulo_no_se_separa_del_cuerpo(host) -> None:
    tid = host.mostrar(
        "Los cambios se guardaron correctamente.",
        titulo="Producto guardado",
        duracion=0,
    )
    QTest.qWait(560)
    aviso = host._avisos[tid]
    espacio_textos = aviso._cuerpo.y() - (aviso._titulo.y() + aviso._titulo.height())
    assert 0 <= espacio_textos <= 4

    aviso.establecer_hover(True)
    QTest.qWait(350)
    rect_x = aviso._rect_cerrar_en_aviso()
    assert rect_x is not None
    QTest.mouseClick(aviso, Qt.MouseButton.LeftButton, pos=rect_x.center().toPoint())
    QTest.qWait(420)
    assert host.avisos == []

def test_gesto_drag_descarta_y_cancel_vuelve(padre) -> None:
    host = HostAvisos(padre, options={"enterDuration": 0.08, "exitDuration": 0.12})
    id1 = host.mostrar("arrastrable", duracion=0)
    QTest.qWait(140)
    aviso = host._avisos[id1]
    y_inicial = aviso.y()

    gestos = aviso.children()
    from ui.widgets.toast.gestos import GestosAviso

    g = next(c for c in gestos if isinstance(c, GestosAviso))
    g.al_presionar(200.0)
    g.al_mover(180.0)
    assert aviso.y() < y_inicial
    g.al_soltar(180.0)
    QTest.qWait(320)
    assert abs(aviso.y() - y_inicial) <= 1

    g.al_presionar(200.0)
    g.al_mover(130.0)
    g.al_soltar(130.0)
    QTest.qWait(220)
    assert host.avisos == []

    host.cerrar()

def test_tint_icono_emoji_y_sin_icono(host) -> None:
    id_tint = host.mostrar(
        "Lanzando",
        tipo="neutral",
        tint={"bg": "#2b1b4d", "fg": "#e9ddff"},
        icono="🎉",
        duracion=0,
    )
    id_sin = host.mostrar("Plano", tipo="success", icono=None, duracion=0)
    QTest.qWait(100)

    av_tint = host._avisos[id_tint]
    av_sin = host._avisos[id_sin]
    assert av_tint.color_fondo().name() == "#2b1b4d"
    assert av_tint._icono.isVisible()
    assert not av_sin._icono.isVisible()

def test_contenido_rico_y_filas(host) -> None:
    contenido = QWidget()
    QVBoxLayout(contenido).addWidget(QLabel("Detalle"))
    host.mostrar("", titulo="Custom", contenido=contenido, duracion=0)
    host.mostrar(
        "",
        titulo="Alerta de stock",
        tipo="warning",
        filas=[Fila("Yerba", "stock 0", True)],
        intro="Sin stock:",
        duracion=0,
    )
    QTest.qWait(120)

    av_custom, av_filas = host.avisos
    assert av_custom._contenido is contenido
    assert isinstance(av_filas._contenido, ContenidoAviso)
    assert av_filas.width() == host.ANCHO_CONTENIDO

def test_reduced_motion_sin_travel_ni_morph(padre) -> None:
    boton = QPushButton("Botón", padre)
    boton.setGeometry(50, 500, 100, 36)
    host = HostAvisos(padre, reduced_motion=True)

    id_av = host.mostrar("Instantáneo", tipo="success", origen=boton, duracion=0)
    aviso = host._avisos[id_av]
    assert id_av not in host._morphing
    assert aviso.y() == host.MARGEN
    assert aviso._estado_transform["opacity"] == 1.0
    assert aviso._estado_transform["blur"] == 0.0

    host.descartar(id_av)
    assert host.avisos == []
    host.cerrar()

def test_live_regions_actualizan_anunciador(host) -> None:
    host.mostrar("Venta guardada", titulo="Listo", tipo="success", duracion=0)
    host.mostrar("Fallo grave", tipo="error", duracion=0)
    QTest.qWait(40)

    assert "Venta guardada" in host._anunciador_amable.text()
    assert "Fallo grave" in host._anunciador_asertivo.text()

def test_resize_del_padre_reubica(host, padre) -> None:
    host.mostrar("hola", posicion="top-right", duracion=0)
    QTest.qWait(100)
    aviso = host.avisos[0]

    padre.resize(1100, 600)
    QTest.qWait(80)
    assert aviso.x() + aviso.width() == 1100 - host.MARGEN

    padre.resize(360, 500)
    QTest.qWait(80)
    assert aviso.width() == 360 - 2 * host.MARGEN
    assert aviso.x() == host.MARGEN
