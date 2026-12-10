from __future__ import annotations

import pytest


@pytest.fixture(scope="session")
def aplicacion_global():
    """Mantiene viva una única QApplication durante toda la sesión de tests.

    PyQt destruye los QObject sin padre (como el ``qconfig`` de Fluent) cuando
    la QApplication se garbage-colecciona. Si cada test crea su propia
    instancia y la suelta, los widgets Fluent dejan de poder crearse a mitad
    de la sesión. Reutilizar una única aplicación evita ese problema.
    """
    from PyQt6.QtWidgets import QApplication
    from ui.compat_fluent import aplicar_parches
    from ui.estilos import aplicar_color_fluent

    app = QApplication.instance() or QApplication([])
    aplicar_parches()
    aplicar_color_fluent(app)
    return app


@pytest.fixture(autouse=True)
def _aplicacion_viva(aplicacion_global, monkeypatch, tmp_path_factory):
    """Garantiza que exista una QApplication viva antes de cada test."""
    from qfluentwidgets import Theme, setTheme
    from services import preferencias

    setTheme(Theme.LIGHT)
    ruta_tmp = tmp_path_factory.mktemp("pref") / "preferencias.json"
    monkeypatch.setattr(preferencias, "ARCHIVO_PREFERENCIAS", ruta_tmp)
    monkeypatch.setattr(preferencias, "modo_oscuro", lambda ruta=None: False)
    # Hashing a costo de producción (12) en cada alta de usuario domina varios
    # tests de sesión; a costo 4 el roundtrip de verificar se ejercita igual.
    from models import usuario as usuario_modelo

    monkeypatch.setattr(usuario_modelo, "COSTOS_BCRYPT", 4)
    yield aplicacion_global
    # Limpieza entre tests: sin esto, workers o widgets muertos de un test
    # quedan registrados en el pool y en el styleSheetManager de Fluent, y
    # el próximo cambio de tema (conftest o GestorTema) segfaultea al
    # repintarlos. En serial el orden de archivos lo disimulaba; en paralelo
    # (xdist) los workers agrupan otros archivos y el estado sucio aparece.
    from PyQt6 import sip
    from PyQt6.QtCore import QThreadPool

    QThreadPool.globalInstance().waitForDone(3000)
    for w in list(aplicacion_global.topLevelWidgets()):
        try:
            if not sip.isdeleted(w):
                sip.delete(w)
        except Exception:
            pass
    try:
        from qfluentwidgets.common.style_sheet import styleSheetManager

        for widget in list(styleSheetManager.widgets.keys()):
            try:
                if sip.isdeleted(widget):
                    styleSheetManager.deregister(widget)
            except Exception:
                styleSheetManager.deregister(widget)
    except Exception:
        pass
    aplicacion_global.processEvents()


@pytest.fixture(autouse=True)
def sin_licencia_real():
    """La edición libre no tiene licencia: no hay nada que enmascarar."""
    yield


@pytest.fixture
def sin_motor_compilado():
    """La edición libre no trae motores compilados: no hay nada que apagar."""
    yield


@pytest.fixture
def sin_plugins(tmp_path):
    """La edición libre no tiene plugins: no hay nada que deshabilitar."""
    yield None
