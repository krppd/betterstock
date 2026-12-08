from repositories.comercio_repositorio import ComercioRepositorio
from services.gestor_comercio import GestorComercio
from views.ventana_configuracion import VentanaConfiguracion


def ventana_configurada(tmp_path):
    gestor = GestorComercio(ComercioRepositorio(tmp_path / "comercio.db"))
    gestor.inicializar()
    gestor.configurar("Kiosco")
    return VentanaConfiguracion(gestor)


def test_controles_de_configuracion_tienen_nombres_descriptivos(tmp_path):
    ventana = ventana_configurada(tmp_path)
    assert ventana.ui.lblNombre.buddy() is ventana.ui.txtNombre
    assert ventana.ui.txtNombre.accessibleName() == ventana.ui.lblNombre.text()
    assert ventana.cmbPapelTicket.accessibleName() == "Papel del ticket"
    assert "hora" in ventana.swMostrarReloj.accessibleName()
    assert "internet" in ventana.swFotosEnLinea.accessibleName()
    ventana.close()
