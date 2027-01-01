from __future__ import annotations

import pytest

from models import validacion_identificador as validacion


@pytest.mark.parametrize("valor,esperado", [
    ("20123456786", "20-12345678-6"),
    ("20-12345678-6", "20-12345678-6"),
    (" 30123456781 ", "30-12345678-1"),
    ("20-123456789", "20-12345678-9"),
    ("2012345678-9", "20-12345678-9"),
    ("sin numero", "sin numero"),
    ("１２-１２３４５６７８-６", "１２-１２３４５６７８-６"),
])
def test_normalizar_cuit(motor, valor, esperado) -> None:
    assert validacion.normalizar_cuit(valor) == esperado


@pytest.mark.parametrize("valor,esperado", [
    ("20-12345678-6", True),
    ("20123456786", True),
    ("30123456781", True),
    ("20-12345678-7", False),
    ("2012345678", False),
    ("20-1234a678-6", False),
    ("20-12345678-6-", False),
])
def test_es_cuit_valido(motor, valor, esperado) -> None:
    assert validacion.es_cuit_valido(valor) is esperado


@pytest.mark.parametrize("valor,esperado", [
    ("20-12345678-6", "persona"),
    ("24-12345678-1", "persona"),
    ("30123456781", "sociedad"),
    ("20-12345678-7", ""),
    ("", ""),
])
def test_tipo_de_identificador(motor, valor, esperado) -> None:
    assert validacion.tipo_de_identificador(valor) == esperado
