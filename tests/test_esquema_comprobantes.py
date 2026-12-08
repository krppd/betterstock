from contextlib import closing

from repositories.sqlite import conectar


def test_base_nueva_no_crea_columna_pdf(tmp_path):
    with closing(conectar(tmp_path)) as conexion:
        columnas = {fila["name"] for fila in conexion.execute("PRAGMA table_info(comprobantes)")}
        assert "archivo_pdf" not in columnas
        assert "creado_en" in columnas


def test_base_preexistente_con_pdf_conserva_comprobantes_y_sigue_operativa(tmp_path):
    with closing(conectar(tmp_path)) as conexion:
        conexion.execute("ALTER TABLE comprobantes ADD COLUMN archivo_pdf TEXT DEFAULT ''")
        conexion.execute(
            "INSERT INTO comprobantes(tipo_cbte, pto_vta, nro_cbte, fecha_emision,"
            " cuit_emisor, doc_tipo, doc_nro, total, neto, archivo_pdf)"
            " VALUES (1, 1, 123, '2026-01-01', '', 99, '', 100, 100, 'historico.pdf')"
        )
        conexion.commit()

    with closing(conectar(tmp_path)) as conexion:
        registro = conexion.execute("SELECT nro_cbte, total, archivo_pdf FROM comprobantes").fetchone()
        assert tuple(registro) == (123, 100, "historico.pdf")
        conexion.execute(
            "INSERT INTO comprobantes(tipo_cbte, pto_vta, nro_cbte, fecha_emision,"
            " cuit_emisor, doc_tipo, doc_nro, total, neto)"
            " VALUES (1, 1, 124, '2026-01-02', '', 99, '', 22, 22)"
        )
        conexion.commit()

    with closing(conectar(tmp_path)) as conexion:
        registros = conexion.execute(
            "SELECT nro_cbte, total, archivo_pdf FROM comprobantes ORDER BY nro_cbte"
        )
        assert [tuple(registro) for registro in registros] == [
            (123, 100, "historico.pdf"), (124, 22, ""),
        ]
