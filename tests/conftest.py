from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest


@pytest.fixture
def fallar_al_confirmar():
    def instalar(base, evento):
        with closing(sqlite3.connect(base)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("CREATE TABLE padre_ref(id INTEGER PRIMARY KEY)")
            db.execute("CREATE TABLE hijo_ref(padre_id INTEGER REFERENCES padre_ref(id)"
                       " DEFERRABLE INITIALLY DEFERRED)")
            db.execute(f"CREATE TRIGGER fallo AFTER {evento} BEGIN"
                       " INSERT INTO hijo_ref(padre_id) VALUES (999); END")

    return instalar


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
    from models import usuario as usuario_modelo

    monkeypatch.setattr(usuario_modelo, "COSTOS_BCRYPT", 4)
    yield aplicacion_global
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


@pytest.fixture(params=["rust"])
def motor(request):
    return request.param


@pytest.fixture
def sin_plugins(tmp_path):
    """La edición libre no tiene plugins: no hay nada que deshabilitar."""
    yield None
