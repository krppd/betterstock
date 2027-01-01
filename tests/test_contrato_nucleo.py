import inspect
import json
from pathlib import Path
import sqlite3
from contextlib import closing

import pytest

from services.excepciones import ErrorValidacion
from utils import nucleo

CONTRATO = json.loads((Path(__file__).resolve().parents[1] / "core" / "contract.json").read_text())
CORE = nucleo.nativo


def test_contrato_versiones_y_firmas():
    assert CORE.VERSION_API == CONTRATO["api_version"]
    assert CORE.db_version_esquema() == CONTRATO["sqlite_schema_version"]
    for funciones in CONTRATO["modules"].values():
        for nombre, firma in funciones.items():
            assert str(inspect.signature(getattr(CORE, nombre))) == firma, nombre


def test_contrato_calculos_comunes():
    assert CORE.producto_precio_vigente(100, 0) == (100, False)
    assert CORE.producto_precio_vigente(100, 75) == (75, True)
    assert CORE.venta_cantidad_acumulada(0.1, 0.2) == 0.3
    assert CORE.venta_cantidad_restante(0.5, False) is None
    assert CORE.venta_cantidad_restante(2.5, False) == 1.5
    assert CORE.venta_cantidad_restante(2.5, True) is None
    assert CORE.venta_totales([(100, 2, 10)], 10, 5) == (180, 18, 8.1, 170.1)
    assert CORE.fecha_rango_mes(2024, 2) == ("2024-02-01", "2024-02-29")


@pytest.mark.parametrize("medio,pagos", [
    ("debito", []), ("credito", []), ("mixto", []), ("fiado", []),
    ("", [("efectivo", 40, "", 40), ("mercadopago", 60, "", 60)]),
])
def test_contrato_free_rechaza_cobros_no_admitidos_directamente(tmp_path, medio, pagos):
    base = str(tmp_path / "contrato.db")
    CORE.db_inicializar(base)
    datos = {
        "fecha_iso": "2027-01-01", "hora": "10:00:00",
        "lineas": [("COMODIN-1", "Prueba", 1, 100, 21, 0)],
        "descuento_global": 0, "recargo": 0, "usuario": "prueba",
        "cliente": "", "medio_pago": medio, "datos_pago": "",
        "monto_recibido": 100, "pagos": pagos, "motivo": "Venta",
    }
    assert set(datos) == set(CONTRATO["sale_input_keys"])
    with pytest.raises(ErrorValidacion):
        CORE.venta_cobrar(base, datos)
    with closing(sqlite3.connect(base)) as db:
        assert db.execute("SELECT COUNT(*) FROM ventas").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM movimientos").fetchone() == (0,)
    assert tuple(CORE.venta_medios_admitidos()) == ("efectivo", "mercadopago", "transferencia")
    datos["medio_pago"] = " Efectivo "
    datos["pagos"] = []
    resultado = CORE.venta_cobrar(base, datos)
    assert set(resultado) == set(CONTRATO["sale_output_keys"])
    assert resultado["total"] == 100
    assert resultado["medio_pago"] == "efectivo"
