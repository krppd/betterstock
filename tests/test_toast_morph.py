from __future__ import annotations

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QPushButton, QWidget

from ui.widgets.toast.host import HostAvisos
from ui.widgets.toast.morph import _PielViajera, morph_desde_origen

def test_morph_arranca_en_posicion_y_tamano_del_origen(aplicacion_global) -> None:
    padre = QWidget()
    padre.resize(900, 700)
    boton = QPushButton("Guardar", padre)
    boton.setGeometry(620, 560, 120, 42)
    boton.setStyleSheet("QPushButton { background-color: #2DBC66; border-radius: 10px; }")
    padre.show()
    QTest.qWait(30)

    host = HostAvisos(padre, options={"morph": {"maxDuration": 350}})
    id_aviso = host.mostrar("Producto guardado", tipo="success", origen=boton, duracion=5000)

    overlays = padre.findChildren(_PielViajera)
    assert len(overlays) == 1
    overlay = overlays[0]
    assert overlay.isVisible()

    pos_overlay = overlay.pos() + QPoint(overlay.MARGEN, overlay.MARGEN)
    assert abs(pos_overlay.x() - boton.x()) <= 2
    assert abs(pos_overlay.y() - boton.y()) <= 2
    assert abs(overlay.estado["width"] - boton.width()) <= 2
    assert abs(overlay.estado["height"] - boton.height()) <= 2

    assert boton.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents) is True
    assert boton.graphicsEffect() is not None
    assert boton.graphicsEffect().opacity() == 0.0
    assert id_aviso in host._morphing

    QTest.qWait(450)
    assert id_aviso not in host._morphing
    assert len(host.avisos) == 1
    assert not host.avisos[0]._en_morph
    QTest.qWait(360)
    assert boton.graphicsEffect() is None

    host.cerrar()
    padre.close()
    padre.deleteLater()

def test_morph_settle_es_idempotente_y_cierra_overlay(aplicacion_global) -> None:
    padre = QWidget()
    padre.resize(800, 600)
    boton = QPushButton("Acción", padre)
    boton.setGeometry(40, 500, 110, 36)
    padre.show()
    QTest.qWait(20)

    host = HostAvisos(padre)
    aviso_id = host.mostrar("Hecho", tipo="info", origen=boton, duracion=0)
    aviso = host.avisos[0]

    asentados: list[bool] = []
    ctrl = morph_desde_origen(
        aviso=aviso,
        origin=boton,
        options={"maxDuration": 800},
        on_settle=lambda: asentados.append(True),
    )
    ctrl.settle()
    ctrl.settle()
    assert asentados == [True]
    assert not aviso._en_morph

    host.descartar(aviso_id)
    QTest.qWait(360)
    host.cerrar()
    padre.close()
    padre.deleteLater()
