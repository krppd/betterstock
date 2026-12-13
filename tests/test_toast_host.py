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

    items = host.itemsAt("top-right")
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

    host.onPointerEnter("top-right", id3)
    assert host.isExpanded("top-right") is True
    QTest.qWait(220)

    assert av_viejo.y() > y_colapsado_viejo
    assert av_viejo.y() > av_medio.y() > av_nuevo.y()
    assert math.isclose(av_viejo._estado_transform["scale"], 1.0, abs_tol=1e-2)

    host.onPointerLeave("top-right", id3)
    QTest.qWait(20)
    host.onPointerEnter("top-right", id2)
    QTest.qWait(80)
    assert host.isExpanded("top-right") is True

    host.onPointerLeave("top-right", id2)
    QTest.qWait(120)
    assert host.isExpanded("top-right") is False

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

def test_fila_larga_se_apila_y_preserva_el_texto_completo(host) -> None:
    nombre = "UnProductoSinEspacios" * 8
    badge = "insignia-extremadamente-larga" * 6
    tid = host.mostrar("", filas=[Fila(nombre, badge, True)], duracion=0)
    fila = host._avisos[tid]._contenido._renglones[0]
    assert fila.nombre.text().endswith("…")
    assert fila.nombre.toolTip() == nombre
    assert fila.badge.text().endswith("…")
    assert fila.badge.accessibleName() == badge
    assert fila.badge.x() == fila.nombre.x()
    assert fila.badge.y() > fila.nombre.geometry().bottom()
    assert fila.rect().contains(fila.nombre.geometry())
    assert fila.rect().contains(fila.badge.geometry())


def test_ancho_se_adapta_y_el_badge_no_deja_unidad_huerfana(host) -> None:
    nombre, badge = "Yogur Bebible Ilolay Vainilla 1 L", "stock 3, mínimo 6"
    tid = host.mostrar("", titulo="Alerta", intro="Sin stock:",
                       filas=[Fila(nombre, badge)], duracion=0)
    av = host._avisos[tid]
    fila = av._contenido._renglones[0]
    assert fila.nombre.text().startswith(nombre[:20])
    assert fila.badge.text() == badge
    assert not fila.nombre.geometry().intersects(fila.badge.geometry())
    assert host.ANCHO_CONTENIDO <= av.width() <= host.ANCHO_MAX


def test_actualizacion_fallida_no_marca_reinicios_y_reintenta(host, monkeypatch) -> None:
    tid = host.mostrar("hola", duracion=5000, key="reintento")
    aviso = host._avisos[tid]
    marca = host._reinicios[tid]
    original = type(aviso).preparar

    def falla(self, datos) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(type(aviso), "preparar", falla)
    try:
        with pytest.raises(RuntimeError):
            host.mostrar("nuevo texto", duracion=6000, key="reintento")
        assert host._reinicios[tid] == marca
    finally:
        monkeypatch.setattr(type(aviso), "preparar", original)

    host._sincronizar()
    assert host._reinicios[tid] == marca + 1


def test_lista_se_colapsa_con_el_padre_y_recalcula_al_actualizar(host, padre) -> None:
    filas = [Fila("Producto " + str(i), "stock 0") for i in range(16)]
    tid = host.mostrar("", titulo="Alerta", intro="Productos:", filas=filas, duracion=0)
    av = host._avisos[tid]
    padre.resize(380, 370)
    QTest.qWait(20)
    contenido = av._contenido
    visibles = [r for r in contenido._renglones if r.isVisible()]
    assert 0 < len(visibles) < len(filas)
    assert contenido._resumen.text() == f"+{len(filas) - len(visibles)} más"
    assert av.height() <= round(padre.height() * 0.55)
    assert all(r.geometry().bottom() < s.y() for r, s in zip(visibles, visibles[1:], strict=False))
    antes = av.height()
    contenido.actualizar(filas=[Fila("Uno", "stock 2")])
    QTest.qWait(20)
    assert contenido._resumen.isHidden()
    assert av.height() < antes


def test_reducir_movimiento_durante_entrada_hover_y_salida(host):
    saliente = host.mostrar("Cerrando", duracion=0)
    host.descartar(saliente)
    assert saliente in host._saliendo
    actual = host.mostrar("Visible", duracion=5000, posicion="bottom-left")
    aviso = host._avisos[actual]
    aviso.establecer_hover(True)
    host.reduced_motion = True
    assert saliente not in host._saliendo
    assert host.avisos == [aviso]
    assert aviso._hover_scale == 1.0
    assert aviso._estado_transform["opacity"] == 1.0
    assert aviso._estado_transform["blur"] == 0.0
    assert host._timers.tiene(actual)
    host.descartar(actual)
    assert not host.avisos
    assert not host._timers.tiene(actual)


@pytest.mark.parametrize("restaurando", [False, True])
def test_reducir_movimiento_restaura_el_origen_sin_espera(host, padre, restaurando):
    from PyQt6.QtWidgets import QGraphicsOpacityEffect

    from ui.widgets.toast import morph

    boton = QPushButton("Guardar", padre)
    boton.setGeometry(50, 500, 100, 36)
    efecto = QGraphicsOpacityEffect(boton)
    efecto.setOpacity(0.6)
    boton.setGraphicsEffect(efecto)
    boton.show()
    actual = host.mostrar("Guardado", duracion=0, origen=boton)
    assert actual in host._morphing
    if restaurando:
        host._morph_controllers[actual].settle()
        assert id(boton) in morph._origenes_timers
    host.reduced_motion = True
    assert actual not in host._morphing
    assert not host._avisos[actual]._en_morph
    assert id(boton) not in morph._origenes_timers
    assert not boton.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert boton.graphicsEffect().opacity() == 0.6
