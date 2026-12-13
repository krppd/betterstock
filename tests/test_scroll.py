from __future__ import annotations

import pytest
from PyQt6.QtCore import QEvent, QPointF, QPoint, QCoreApplication, Qt
from PyQt6.QtGui import QKeyEvent, QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtCharts import QChartView
from PyQt6.QtWidgets import QAbstractItemView, QApplication, QComboBox, QPlainTextEdit, QTableWidget

from ui.estilos import PULGAR_SCROLL, PULGAR_SCROLL_HOVER, PULGAR_SCROLL_PRESIONADO, TEMA_APP
from ui import scroll_suave
from ui.scroll_suave import FiltroScrollSuave


def reglas_scrollbar() -> list[str]:
    return [bloque.split("{")[0].strip() for bloque in TEMA_APP.split("}") if "QScrollBar" in bloque]


def test_hay_reglas_de_scrollbar() -> None:
    assert len(reglas_scrollbar()) == 16


def test_ninguna_regla_de_scrollbar_usa_coma() -> None:
    for regla in reglas_scrollbar():
        assert "," not in regla, regla


def test_ambas_orientaciones_tienen_ancho_y_alto() -> None:
    assert "QScrollBar:vertical" in reglas_scrollbar()
    assert "QScrollBar:horizontal" in reglas_scrollbar()


def test_pulgar_con_color_de_tema() -> None:
    assert PULGAR_SCROLL in TEMA_APP
    assert PULGAR_SCROLL_HOVER in TEMA_APP
    assert PULGAR_SCROLL_PRESIONADO in TEMA_APP


def test_pulgar_mas_oscuro_en_hover_y_presionado() -> None:
    assert int(PULGAR_SCROLL_HOVER[1:], 16) < int(PULGAR_SCROLL[1:], 16)
    assert int(PULGAR_SCROLL_PRESIONADO[1:], 16) < int(PULGAR_SCROLL_HOVER[1:], 16)


def test_pulgar_con_tamano_minimo_y_radio() -> None:
    assert "min-height: 30px" in TEMA_APP
    assert "min-width: 30px" in TEMA_APP
    assert "border-radius: 4px" in TEMA_APP


def test_flechas_ocultas() -> None:
    assert "QScrollBar::add-line:vertical { height: 0px; }" in TEMA_APP
    assert "QScrollBar::sub-line:vertical { height: 0px; }" in TEMA_APP
    assert "QScrollBar::add-line:horizontal { width: 0px; }" in TEMA_APP
    assert "QScrollBar::sub-line:horizontal { width: 0px; }" in TEMA_APP


def test_carril_invisible() -> None:
    assert "QScrollBar::add-page:vertical { background: none; }" in TEMA_APP
    assert "QScrollBar::sub-page:vertical { background: none; }" in TEMA_APP
    assert "QScrollBar::add-page:horizontal { background: none; }" in TEMA_APP
    assert "QScrollBar::sub-page:horizontal { background: none; }" in TEMA_APP


@pytest.fixture(scope="session")
def aplicacion() -> QApplication:
    existente = QApplication.instance()
    if existente is not None:
        return existente
    return QApplication([])


class Espia(FiltroScrollSuave):

    def __init__(self, padre: object | None = None) -> None:
        super().__init__(padre)
        self.decisiones: list[bool] = []

    def eventFilter(self, objetivo, evento) -> bool:
        resultado = super().eventFilter(objetivo, evento)
        if evento.type() == QEvent.Type.Wheel:
            self.decisiones.append(resultado)
        return resultado


@pytest.fixture()
def filtro(aplicacion: QApplication) -> Espia:
    espia = Espia()
    aplicacion.installEventFilter(espia)
    yield espia
    aplicacion.removeEventFilter(espia)


def rueda(widget, dy: int = 120, dx: int = 0, pixel: QPoint | None = None,
          modificadores: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
          espiar: Espia | None = None) -> bool:
    evento = QWheelEvent(
        QPointF(10, 10), QPointF(10, 10), pixel if pixel is not None else QPoint(), QPoint(dx, dy),
        Qt.MouseButton.NoButton, modificadores, Qt.ScrollPhase.NoScrollPhase, False,
    )
    if espiar is not None:
        espiar.decisiones.clear()
    QCoreApplication.sendEvent(widget, evento)
    if espiar is not None and espiar.decisiones:
        return espiar.decisiones[0]
    return True


def tabla_pixel(filas, columnas):
    tabla = QTableWidget(filas, columnas)
    tabla.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    tabla.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    return tabla


def test_mostrar_no_cambia_el_modo_elegido(aplicacion, filtro):
    combo = QComboBox()
    combo.addItems([str(i) for i in range(200)])
    combo.view().setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerItem)
    combo.show()
    combo.showPopup()
    aplicacion.processEvents()
    assert combo.view().verticalScrollMode() == QAbstractItemView.ScrollMode.ScrollPerItem
    combo.hidePopup()


@pytest.mark.parametrize("dy", [120, -120])
def test_rueda_en_limite_alcanza_el_contenedor(aplicacion, filtro, dy):
    from PyQt6.QtWidgets import QScrollArea, QWidget
    exterior = QScrollArea()
    cuerpo = QWidget()
    cuerpo.resize(400, 900)
    interior = tabla_pixel(100, 3)
    interior.setParent(cuerpo)
    interior.setGeometry(0, 300, 230, 100)
    exterior.setWidget(cuerpo)
    exterior.resize(300, 230)
    exterior.show()
    aplicacion.processEvents()
    barra = exterior.verticalScrollBar()
    barra.setValue(280)
    interna = interior.verticalScrollBar()
    limite = interna.minimum() if dy > 0 else interna.maximum()
    interna.setValue(limite)
    rueda(interior.viewport(), dy=dy)
    assert interna.value() == limite
    assert (280 - barra.value()) * dy > 0
    exterior.close()


def test_rueda_de_tabla_se_consume(aplicacion: QApplication, filtro: Espia) -> None:
    tabla = tabla_pixel(300, 4)
    tabla.show()
    aplicacion.processEvents()
    assert rueda(tabla.viewport(), dy=-120, espiar=filtro) is True


def test_rueda_anima_hasta_el_destino(aplicacion: QApplication, monkeypatch, filtro: FiltroScrollSuave) -> None:
    monkeypatch.setattr(scroll_suave, "_es_windows_10", lambda: False)
    monkeypatch.setattr(scroll_suave, "_windows_reduce_animaciones", lambda consulta=None: False)
    tabla = tabla_pixel(300, 4)
    tabla.show()
    aplicacion.processEvents()
    barra = tabla.verticalScrollBar()
    barra.setValue(200)
    rueda(tabla.viewport())
    assert barra.value() == 200
    QTest.qWait(400)
    assert barra.value() == 160


def test_rueda_acumula_varias_veces(aplicacion: QApplication, monkeypatch, filtro: FiltroScrollSuave) -> None:
    monkeypatch.setattr(scroll_suave, "_es_windows_10", lambda: False)
    monkeypatch.setattr(scroll_suave, "_windows_reduce_animaciones", lambda consulta=None: False)
    tabla = tabla_pixel(300, 4)
    tabla.show()
    aplicacion.processEvents()
    barra = tabla.verticalScrollBar()
    barra.setValue(200)
    for _ in range(5):
        rueda(tabla.viewport())
    QTest.qWait(400)
    assert barra.value() == 0


def test_rueda_se_interrumpe_con_otra(aplicacion: QApplication, monkeypatch, filtro: FiltroScrollSuave) -> None:
    monkeypatch.setattr(scroll_suave, "_es_windows_10", lambda: False)
    monkeypatch.setattr(scroll_suave, "_windows_reduce_animaciones", lambda consulta=None: False)
    tabla = tabla_pixel(300, 4)
    tabla.show()
    aplicacion.processEvents()
    barra = tabla.verticalScrollBar()
    barra.setValue(200)
    rueda(tabla.viewport())
    QTest.qWait(40)
    parcial = barra.value()
    rueda(tabla.viewport())
    QTest.qWait(40)
    assert barra.value() <= parcial
    QTest.qWait(400)
    assert barra.value() == 120


def test_trackpad_va_directo_sin_animar(aplicacion: QApplication, filtro: FiltroScrollSuave) -> None:
    tabla = tabla_pixel(300, 4)
    tabla.show()
    aplicacion.processEvents()
    barra = tabla.verticalScrollBar()
    barra.setValue(200)
    rueda(tabla.viewport(), dy=-120, pixel=QPoint(0, 120))
    assert barra.value() == 80


def test_rueda_al_tope_no_pasa_del_rango(aplicacion: QApplication, filtro: FiltroScrollSuave) -> None:
    tabla = tabla_pixel(300, 4)
    tabla.show()
    aplicacion.processEvents()
    barra = tabla.verticalScrollBar()
    barra.setValue(barra.maximum())
    rueda(tabla.viewport(), dy=-120)
    QTest.qWait(400)
    assert barra.value() == barra.maximum()


def test_rueda_al_reves_en_el_tope_no_mueve(aplicacion: QApplication, filtro: FiltroScrollSuave) -> None:
    tabla = tabla_pixel(300, 4)
    tabla.show()
    aplicacion.processEvents()
    barra = tabla.verticalScrollBar()
    barra.setValue(0)
    rueda(tabla.viewport())
    QTest.qWait(400)
    assert barra.value() == 0


def test_rueda_horizontal_sobre_tabla(aplicacion: QApplication, filtro: Espia) -> None:
    tabla = tabla_pixel(4, 60)
    tabla.setFixedWidth(300)
    tabla.show()
    aplicacion.processEvents()
    barra = tabla.horizontalScrollBar()
    assert barra.maximum() > barra.minimum()
    assert rueda(tabla.viewport(), dy=0, dx=-120, espiar=filtro) is True


def test_rueda_con_control_no_se_toca(aplicacion: QApplication, filtro: Espia) -> None:
    tabla = tabla_pixel(300, 4)
    tabla.show()
    aplicacion.processEvents()
    assert rueda(tabla.viewport(), modificadores=Qt.KeyboardModifier.ControlModifier, espiar=filtro) is False


def test_grafico_no_se_intercepta(aplicacion: QApplication, filtro: Espia) -> None:
    grafico = QChartView()
    grafico.show()
    aplicacion.processEvents()
    assert rueda(grafico, espiar=filtro) is False


def test_texto_no_se_intercepta(aplicacion: QApplication, filtro: Espia) -> None:
    texto = QPlainTextEdit("linea\n" * 400)
    texto.show()
    aplicacion.processEvents()
    assert rueda(texto.viewport(), espiar=filtro) is False


def test_el_filtro_no_consume_el_teclado(aplicacion: QApplication, filtro: Espia) -> None:
    vistos: list[bool] = []

    class Espia(FiltroScrollSuave):
        def eventFilter(self, objetivo, evento) -> bool:
            resultado = super().eventFilter(objetivo, evento)
            if evento.type() in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
                vistos.append(resultado)
            return resultado

    espia_teclado = Espia()
    aplicacion.installEventFilter(espia_teclado)
    tabla = tabla_pixel(50, 3)
    tabla.show()
    aplicacion.processEvents()
    for tecla in (Qt.Key.Key_F1, Qt.Key.Key_F3, Qt.Key.Key_Escape, Qt.Key.Key_Down,
                  Qt.Key.Key_PageUp, Qt.Key.Key_PageDown, Qt.Key.Key_Home, Qt.Key.Key_End):
        QCoreApplication.sendEvent(tabla, QKeyEvent(QEvent.Type.KeyPress, tecla, Qt.KeyboardModifier.NoModifier))
    assert vistos
    assert not any(vistos)


@pytest.mark.parametrize("sistema,local", [(True, False), (False, True)])
def test_movimiento_reducido_desplaza_sin_espera(aplicacion, filtro, monkeypatch, sistema, local):
    from services.preferencias import CLAVE_REDUCIR_ANIMACIONES
    monkeypatch.setattr("ui.scroll_suave._windows_reduce_animaciones", lambda: sistema)
    anterior = aplicacion.property(CLAVE_REDUCIR_ANIMACIONES)
    aplicacion.setProperty(CLAVE_REDUCIR_ANIMACIONES, local)
    try:
        tabla = tabla_pixel(300, 4)
        tabla.show()
        aplicacion.processEvents()
        barra = tabla.verticalScrollBar()
        barra.setValue(200)
        rueda(tabla.viewport())
        assert barra.value() == 160
    finally:
        aplicacion.setProperty(CLAVE_REDUCIR_ANIMACIONES, anterior)


def test_consulta_de_animaciones_windows():
    from ui.scroll_suave import _windows_reduce_animaciones
    def desactivadas(accion, reservado, puntero, flags):
        import ctypes
        assert accion == 0x1042
        ctypes.cast(puntero, ctypes.POINTER(ctypes.c_int))[0] = 0
        return 1

    assert _windows_reduce_animaciones(desactivadas)
    assert not _windows_reduce_animaciones(lambda *args: 0)


def test_configuracion_persiste_movimiento_al_guardar(aplicacion, tmp_path, monkeypatch):
    from services import preferencias
    from repositories.comercio_repositorio import ComercioRepositorio
    from services.gestor_comercio import GestorComercio
    from views.ventana_configuracion import VentanaConfiguracion
    monkeypatch.setattr(preferencias, "ARCHIVO_PREFERENCIAS", tmp_path / "preferencias.json")
    gestor = GestorComercio(ComercioRepositorio(tmp_path / "comercio.db"))
    gestor.inicializar()
    gestor.configurar("Kiosco")
    ventana = VentanaConfiguracion(gestor)
    anterior = aplicacion.property(preferencias.CLAVE_REDUCIR_ANIMACIONES)
    try:
        ventana.swReducirAnimaciones.setChecked(True)
        assert not preferencias.reducir_animaciones()
        ventana.ui.btnGuardar.click()
        assert preferencias.reducir_animaciones()
        assert aplicacion.property(preferencias.CLAVE_REDUCIR_ANIMACIONES) is True
        nueva = VentanaConfiguracion(gestor)
        assert nueva.swReducirAnimaciones.isChecked()
        nueva.close()
    finally:
        ventana.close()
        aplicacion.setProperty(preferencias.CLAVE_REDUCIR_ANIMACIONES, anterior)


def test_win10_no_consulta_animaciones_para_desplazamiento_directo(aplicacion, filtro, monkeypatch):
    consultas = []
    monkeypatch.setattr(scroll_suave, "_es_windows_10", lambda: True)
    monkeypatch.setattr(scroll_suave, "_windows_reduce_animaciones", lambda: consultas.append(1))
    monkeypatch.setattr(filtro, "_reducir_al_inicio", False)
    tabla = tabla_pixel(300, 4)
    tabla.show()
    aplicacion.processEvents()
    barra = tabla.verticalScrollBar()
    barra.setValue(200)
    rueda(tabla.viewport())
    assert barra.value() == 160
    assert not consultas
    assert not filtro._animaciones
    tabla.close()


def test_reducir_movimiento_completa_la_rueda_pendiente(aplicacion, filtro, monkeypatch):
    from services.preferencias import CLAVE_REDUCIR_ANIMACIONES

    monkeypatch.setattr(scroll_suave, "_es_windows_10", lambda: False)
    monkeypatch.setattr(scroll_suave, "_windows_reduce_animaciones", lambda: False)
    anterior = aplicacion.property(CLAVE_REDUCIR_ANIMACIONES)
    tabla = tabla_pixel(300, 4)
    try:
        aplicacion.setProperty(CLAVE_REDUCIR_ANIMACIONES, False)
        tabla.show()
        aplicacion.processEvents()
        barra = tabla.verticalScrollBar()
        barra.setValue(200)
        rueda(tabla.viewport())
        rueda(tabla.viewport())
        assert barra.value() == 200
        aplicacion.setProperty(CLAVE_REDUCIR_ANIMACIONES, True)
        assert barra.value() == 120
        assert not filtro._pendiente
        aplicacion.setProperty(CLAVE_REDUCIR_ANIMACIONES, False)
        rueda(tabla.viewport())
        assert barra.value() == 120
        assert filtro._pendiente[id(barra)] == 80
    finally:
        aplicacion.setProperty(CLAVE_REDUCIR_ANIMACIONES, anterior)
        tabla.close()
