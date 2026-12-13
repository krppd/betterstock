from __future__ import annotations

from services.notificacion_windows import APP_ID, _ruta_shortcut, construir_xml


def test_toast_xml_con_boton_y_protocolo() -> None:
    assert APP_ID == "BetterStock.POS"
    assert _ruta_shortcut().name == "BetterStock.lnk"
    xml = construir_xml("Alerta de stock", "1 producto en stock crítico.")
    assert "<text>Alerta de stock</text>" in xml
    assert 'content="Ver alertas"' in xml
    assert 'activationType="protocol"' in xml
    assert 'protocol="bs://alertas"' in xml
    assert 'activationType="system"' in xml
    assert "<tag>stock</tag>" in xml


def test_toast_xml_escapa_el_texto() -> None:
    xml = construir_xml('A & B "x"', "stock <critico> & 5%")
    assert "A &amp; B" in xml
    assert "stock &lt;critico&gt; &amp; 5%" in xml
    assert xml.startswith("<toast")
    assert "</toast>" in xml
