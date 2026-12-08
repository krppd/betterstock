from PyQt6.QtWidgets import QMessageBox, QWidget

from views.ventana_base import VentanaBase


class _Ventana(QWidget, VentanaBase):
    pass


def test_cerrar_eleccion_no_toma_la_primera_accion(monkeypatch):
    monkeypatch.setattr(QMessageBox, "exec", lambda dialogo: 0)
    ventana = _Ventana()
    assert ventana.elegir("Acción", "Elegí qué hacer", [
        ("borrar", "Borrar", "destructivo"),
        ("volver", "Cancelar", "rechazar"),
    ]) == "volver"
    assert ventana.elegir("Acción", "Elegí qué hacer", [
        ("borrar", "Borrar", "destructivo"),
    ]) is None


def test_identifica_boton_elegido_aunque_haya_etiquetas_iguales(monkeypatch):
    monkeypatch.setattr(QMessageBox, "exec", lambda dialogo: 0)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda dialogo: dialogo.buttons()[-1])
    ventana = _Ventana()
    assert ventana.elegir("Acción", "Elegí qué hacer", [
        ("primero", "Elegir", "aceptar"),
        ("segundo", "Elegir", "destructivo"),
    ]) == "segundo"
