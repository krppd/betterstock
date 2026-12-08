from __future__ import annotations

import logging


def test_fuente_faltante_advierte_una_vez_sin_archivo(tmp_path, caplog, monkeypatch):
    import config
    from ui import estilos

    monkeypatch.setattr(config, "RECURSOS_DIR", tmp_path)
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(estilos, "_fuentes_cache", None)
    with caplog.at_level(logging.WARNING, logger=estilos.__name__):
        assert estilos._cargar_fuentes() == ""
        assert estilos._cargar_fuentes() == ""
    avisos = [r for r in caplog.records if r.name == estilos.__name__]
    assert len(avisos) == 1
    assert "sustitución de Qt" in avisos[0].getMessage()
    assert not (tmp_path / "output").exists()
