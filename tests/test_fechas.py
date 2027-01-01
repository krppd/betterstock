from datetime import date

import pytest

from services.estadisticas_ventas import EstadisticasVentas
from utils.formato import parsear_fecha


@pytest.mark.parametrize("texto, esperado", [
    ("0001-01-01", date.min),
    ("31-12-9999", date.max),
    ("  2024-2-9  ", date(2024, 2, 9)),
    ("2024-02- 9", date(2024, 2, 9)),
    ("1/2/03", date(2003, 2, 1)),
    ("1/02/0003", date(3, 2, 1)),
    ("31/12/68", date(2068, 12, 31)),
    ("1/1/69", date(1969, 1, 1)),
    ("29/02/00", date(2000, 2, 29)),
    ("29/02/٢٠٢٤", date(2024, 2, 29)),
    ("2٩/02/2024", date(2024, 2, 29)),
    ("29/02/1900", None),
    ("2024-02-30", None),
    ("1/2/3", None),
    ("1/2/123", None),
    ("001/02/2024", None),
    ("2024-0002-01", None),
    ("2024-02-029", None),
    ("2024-02-29T00:00:00", None),
])
def test_formatos_historicos_de_fecha(texto, esperado):
    assert parsear_fecha(texto) == esperado


def test_periodos_inclusivos_y_limites_del_calendario():
    assert EstadisticasVentas.del_mes(2000, 2) == (date(2000, 2, 1), date(2000, 2, 29))
    assert EstadisticasVentas.del_mes(1900, 2) == (date(1900, 2, 1), date(1900, 2, 28))
    assert EstadisticasVentas.del_periodo_anterior(date(2024, 3, 1), date(2024, 3, 3)) == (
        date(2024, 2, 27), date(2024, 2, 29))
    assert EstadisticasVentas.ultimos_dias(1, date.min) == (date.min, date.min)
    with pytest.raises(OverflowError):
        EstadisticasVentas.del_periodo_anterior(date.min, date.min)


@pytest.mark.parametrize("dias, fin", [(2, date.min), (0, date.max), (-(2**63) + 1, date.max)])
def test_ultimos_dias_fuera_del_calendario(dias, fin):
    with pytest.raises(OverflowError):
        EstadisticasVentas.ultimos_dias(dias, fin)


@pytest.mark.parametrize("mes", [-1, 0, 13])
def test_mes_invalido(mes):
    with pytest.raises(ValueError):
        EstadisticasVentas.del_mes(2024, mes)
