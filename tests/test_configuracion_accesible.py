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


def test_codigo_de_anulacion_respeta_la_escala(tmp_path):
    from ui.estilos import aplicar_escala, escala
    from views.ventana_configuracion import TAMANO_CODIGO
    anterior = escala()
    try:
        aplicar_escala(1.5)
        ventana = ventana_configurada(tmp_path)
        assert ventana.lblCodigoGenerado.font().pointSize() == round(TAMANO_CODIGO * 1.5)
        ventana.close()
    finally:
        aplicar_escala(anterior)
