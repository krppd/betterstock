from __future__ import annotations

import pytest

from services.importador import deteccion
from services.importador.modelo import MODO_CATALOGO, MODO_PRECIOS
from services.importador.secciones import (
    detectar_secciones,
    es_fila_de_encabezados,
    es_fila_separadora,
)


@pytest.mark.parametrize("texto,esperado", [
    ("Código de Barras", "codigodebarras"),
    ("PRECIO-VENTA (€)", "precioventa"),
    ("Straße", "strasse"),
    ("Ñandú", "nandu"),
    ("İSTANBUL", "istanbul"),
    ("", ""),
    (None, ""),
])
def test_normalizar_paridad(motor, texto, esperado) -> None:
    assert deteccion.normalizar(texto) == esperado


@pytest.mark.parametrize("muestra,esperado", [
    ("", ","),
    ("codigo,nombre\nA1,Gaseosa", ","),
    ("codigo;nombre\nA1;1.234,56", ";"),
    ("codigo\tnombre\nA1\tGaseosa", "\t"),
    ("codigo|nombre\nA1|Gaseosa", "|"),
    ('"codigo,alterno";nombre\n"A1,x";Gaseosa', ";"),
    ("a,\"b\nc,d", ","),
    ("a\x00b,c\nd\x00e,f", ","),
    ("a;b\nc;d\ne,f\ng,h,i", ";"),
])
def test_detectar_delimitador_paridad(motor, muestra, esperado) -> None:
    assert deteccion.detectar_delimitador(muestra) == esperado


def test_coincidir_columnas_paridad(motor) -> None:
    assert deteccion.coincidir_columnas(
        ["Código de barras", "Descripción", "Costo", "UM"]
    ) == {
        "codigo": 0,
        "nombre": 1,
        "precio_costo": 2,
        "unidad_medida": 3,
    }
    assert deteccion.coincidir_columnas(["Precio", "Código", "Nombre"]) == {
        "nombre": 2,
        "codigo": 1,
        "precio_venta": 0,
    }
    assert deteccion.coincidir_columnas(["nombre", "descripcion"]) == {
        "nombre": 0,
    }
    assert deteccion.coincidir_columnas([None, "", "  "]) == {}


def test_coincidir_columnas_prioriza_alias_largo(motor) -> None:
    columnas = deteccion.coincidir_columnas([
        "precio de lista de venta",
        "precio",
        "descripcion del producto",
    ])
    assert columnas["precio_venta"] == 1
    assert columnas["nombre"] == 2


@pytest.mark.parametrize("texto,esperado", [
    ("1.234,56", 1234.56),
    ("1,234.56", 1234.56),
    ("$ 1.234,56", 1234.56),
    ("1\u00a0234,56", 1234.56),
    ("100%", 100.0),
    ("-50.5", -50.5),
    ("+50,5", 50.5),
    ("1_000,25", 1000.25),
    ("1,2,3", 123.0),
    ("1.2.3", 123.0),
    ("1e3", 1000.0),
    ("0.999,5", 999.5),
    ("no es un numero", None),
    ("", None),
    ("nan", None),
    ("inf", None),
    ("1e999", None),
    ("١٢٣,٥", 123.5),
])
def test_parsear_precio_paridad(motor, texto, esperado) -> None:
    assert deteccion.parsear_precio(texto) == esperado


def test_secciones_paridad(motor) -> None:
    filas = [
        ["CATALOGO"],
        ["Codigo", "Nombre", "Precio"],
        ["A1", "Gaseosa", "100"],
        ["PRECIOS"],
        ["Codigo", "Costo"],
        ["A1", "80"],
    ]
    secciones = detectar_secciones(filas)
    assert [seccion.titulo for seccion in secciones] == ["CATALOGO", "PRECIOS"]
    assert [seccion.tipo_sugerido for seccion in secciones] == [
        MODO_CATALOGO, MODO_PRECIOS,
    ]
    assert secciones[0].filas == [2]
    assert secciones[1].filas == [5]
    assert es_fila_de_encabezados(["Código", "Descripción"])
    assert es_fila_separadora(["PRECIOS", ""])
    assert not es_fila_separadora(["A1", "500"])
