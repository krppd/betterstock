from PyQt6.QtWidgets import QWidget

from repositories.comercio_repositorio import ComercioRepositorio
from services import preferencias
from services.gestor_comercio import GestorComercio
from views.ventana_base import VentanaBase
from views.ventana_configuracion import VentanaConfiguracion


class _Ventana(QWidget, VentanaBase):
    pass


def test_aviso_inicial_respeta_preferencia_guardada(aplicacion_global):
    assert preferencias.guardar_reducir_animaciones(True)
    ventana = _Ventana()
    try:
        ventana.avisar("Movimiento reducido", duracion=0)
        assert ventana._host_avisos().reduced_motion
        assert ventana._host_avisos().avisos[0]._reduced_motion is True
    finally:
        ventana._host_avisos().cerrar()
        ventana.close()


def test_configuracion_actualiza_avisos_existentes_en_ambos_sentidos(aplicacion_global, tmp_path):
    gestor = GestorComercio(ComercioRepositorio(tmp_path / "comercio.db"))
    gestor.inicializar()
    gestor.configurar("Kiosco")
    ventana = _Ventana()
    ventana.avisar("Aviso persistente", duracion=0)
    host = ventana._host_avisos()
    aviso = host.avisos[0]
    anterior = aplicacion_global.property(preferencias.CLAVE_REDUCIR_ANIMACIONES)
    try:
        assert not host.reduced_motion
        for reducir in (True, False):
            config = VentanaConfiguracion(gestor)
            try:
                config.swReducirAnimaciones.setChecked(reducir)
                assert host.reduced_motion is not reducir
                config.ui.btnGuardar.click()
            finally:
                config.close()
            assert host.reduced_motion is reducir
            assert aviso._reduced_motion is (True if reducir else None)
            assert host.avisos[0] is aviso
    finally:
        host.cerrar()
        ventana.close()
        aplicacion_global.setProperty(preferencias.CLAVE_REDUCIR_ANIMACIONES, anterior)
