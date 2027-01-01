from contextlib import closing
from datetime import date, timedelta
import sqlite3
from types import SimpleNamespace

import pytest

from models.venta_registrada import RenglonVenta, VentaRegistrada
from repositories.sqlite import conectar
from repositories.venta_repositorio import VentaRepositorio
from services.estadisticas_ventas import EstadisticasVentas, ProductoVendido, ResumenPeriodo
from utils import nucleo

DESDE = date(2024, 2, 28)
HASTA = DESDE + timedelta(days=2)


@pytest.fixture
def historial(tmp_path):
    base = tmp_path / "ventas.db"
    repo = VentaRepositorio(base)
    repo.agregar(VentaRegistrada(DESDE, "14:00:00", 42.5, [
        RenglonVenta("Z", "Café | té", 2.5, 20, descuento=10),
        RenglonVenta("A", "Galletitas", 2, 2)]))
    repo.agregar(VentaRegistrada(HASTA, "13:00:00", 20, [RenglonVenta("Z", "Otro", 1, 20)]))
    with closing(conectar(base)) as db, db:
        db.execute("INSERT INTO ventas(fecha,hora,total,detalle,estado) "
                   "VALUES(?, '13:00:00', 99, 'A;Ejemplo;3;33.00', 'anulada')", (HASTA.isoformat(),))
        db.executemany("INSERT INTO devoluciones(venta_id,fecha,hora,total,anulada) "
                       "VALUES(1,?,'16:00:00',?,?)",
                       [(DESDE.isoformat(), 28, 0), (HASTA.isoformat(), 4, 0),
                        (HASTA.isoformat(), 200, 1)])
        db.executemany("INSERT INTO devolucion_items(devolucion_id,codigo_producto,cantidad,"
                       "precio_unitario,subtotal) VALUES(1,?,?,?,?)",
                       [("Z", 1.5, 18, 27), ("A", .5, 2, 1)])
    return EstadisticasVentas(repo)


def test_informe_no_duplica_devoluciones_sin_items_o_con_varias_lineas(motor, historial):
    informe = historial.informe(DESDE, HASTA)
    assert informe.resumen == ResumenPeriodo(DESDE, HASTA, 2, 3.5, 30.5, 15.25, 32)
    assert informe.total_por_dia() == [
        (DESDE, 14.5), (date(2024, 2, 29), 0), (HASTA, 16)]
    assert informe.productos == [
        ProductoVendido("Z", "Café | té", 2, 38), ProductoVendido("A", "Galletitas", 1.5, 3)]
    assert [v.id_venta for v in informe.recientes(2)] == [3, 2]
    assert historial.mas_vendidos(DESDE, DESDE, 1) == [
        ProductoVendido("A", "Galletitas", 1.5, 3)]
    assert historial.informe(HASTA, DESDE).resumen.vacio
    assert historial.total_por_dia(HASTA, DESDE) == []


def test_un_solo_rango_y_dos_consultas_de_devoluciones(motor, historial, monkeypatch):
    with closing(sqlite3.connect(historial.base)) as db, db:
        db.executemany("INSERT INTO devoluciones(venta_id,fecha,hora,total) "
                       "VALUES(1,?,'17:00:00',0.01)", [(HASTA.isoformat(),)] * 100)
    sentencias = []
    original = sqlite3.connect

    def registrar(*args, **kwargs):
        db = original(*args, **kwargs)
        db.set_trace_callback(sentencias.append)
        return db

    monkeypatch.setattr(sqlite3, "connect", registrar)
    assert historial.informe(DESDE, HASTA).resumen.total == 29.5
    if motor == "rust":
        assert sentencias == []
    else:
        assert sum("FROM ventas " in s for s in sentencias) == 1
        assert sum("FROM devoluciones " in s for s in sentencias) == 2


def test_panel_usa_la_misma_instantanea_si_otra_caja_devuelve(motor, historial, monkeypatch):
    if motor == "rust":
        def no_listar(*_args, **_kwargs):
            raise AssertionError("el camino nativo no consulta el repositorio Python")
        monkeypatch.setattr(VentaRepositorio, "listar_rango", no_listar)
        with closing(sqlite3.connect(historial.base)) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO devoluciones(venta_id,fecha,hora,total) "
                       "VALUES (2,?,'17:00:00',10)", (HASTA.isoformat(),))
            informe = historial.informe(DESDE, HASTA)
            assert informe.resumen.total == 30.5
            assert informe.total_por_dia()[-1] == (HASTA, 16)
            db.commit()
        assert historial.resumen(DESDE, HASTA).total == 20.5
        return
    listar = VentaRepositorio.listar_rango

    def escribir_despues_de_leer(*args, **kwargs):
        ventas = listar(*args, **kwargs)
        with closing(sqlite3.connect(historial.base)) as db, db:
            db.execute("INSERT INTO devoluciones(venta_id,fecha,hora,total) "
                       "VALUES (2,?,'17:00:00',10)", (HASTA.isoformat(),))
        return ventas

    with monkeypatch.context() as m:
        m.setattr(VentaRepositorio, "listar_rango", escribir_despues_de_leer)
        informe = historial.informe(DESDE, HASTA)
    assert informe.resumen.total == 30.5
    assert informe.total_por_dia()[-1] == (HASTA, 16)
    assert historial.resumen(DESDE, HASTA).total == 20.5

def test_informe_descarta_y_reporta_solo_la_venta_ilegible(motor, historial):
    with closing(sqlite3.connect(historial.base)) as db, db:
        db.execute("INSERT INTO ventas(fecha,hora,total,detalle) VALUES(?, '11:00', 10, 'J1:{')",
                   (DESDE.isoformat(),))
    assert historial.informe(DESDE, HASTA).resumen.total == 30.5
    error, = historial.errores_lectura()
    assert error["fecha"] == "28/02/2024" and "JSON inválido" in error["motivo"]


def test_el_informe_propaga_errores_del_nucleo(historial, monkeypatch):
    def fallar(*_):
        raise RuntimeError("fallo inducido")

    monkeypatch.setattr(nucleo, "nativo", SimpleNamespace(
        estadisticas_informe=fallar))
    with pytest.raises(RuntimeError, match="fallo inducido"):
        historial.informe(DESDE, HASTA)


def test_lee_ventas_legadas_con_campos_nulos_y_nombres_raros(tmp_path):
    base = tmp_path / "legado.db"
    repo = VentaRepositorio(base)
    repo.inicializar()
    with closing(sqlite3.connect(base)) as db, db:
        db.execute(
            "INSERT INTO ventas(fecha,hora,total,detalle,descuento_global,recargo,"
            "monto_recibido,vuelto,estado,medio_pago,datos_pago,usuario,cliente,pagos)"
            " VALUES (?, '09:15:00', 250, ?, NULL, NULL, NULL, NULL, NULL, NULL,"
            " NULL, NULL, NULL, NULL)",
            (DESDE.isoformat(), "1001;Pila;AA | BB;2.5;100.00"))

    venta, = repo.listar()
    assert venta.id_venta == 1
    assert venta.fecha == DESDE and venta.hora == "09:15:00" and venta.total == 250
    assert venta.detalle == [RenglonVenta("1001", "Pila;AA | BB", 2.5, 100.0)]
    assert venta.estado == VentaRegistrada.ESTADO_ACTIVA
    assert venta.medio_pago == "" and venta.pagos == ()
    assert venta.descuento_global == venta.recargo == 0
    assert venta.monto_recibido == venta.vuelto == 0
    assert [v.to_dict() for v in repo.listar_rango(DESDE, DESDE)] == [venta.to_dict()]
    assert [v.to_dict() for v in repo.del_dia(DESDE)] == [venta.to_dict()]
    assert repo.buscar(1).to_dict() == venta.to_dict()
    assert repo.errores_lectura == []


def test_lee_campos_guardados_como_blob_y_reporta_un_blob_ilegible(tmp_path):
    base = tmp_path / "blob.db"
    repo = VentaRepositorio(base)
    repo.inicializar()
    with closing(sqlite3.connect(base)) as db, db:
        db.execute(
            "INSERT INTO ventas(fecha,hora,total,detalle,monto_recibido,estado,"
            "medio_pago,pagos) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (DESDE.isoformat(), sqlite3.Binary(b"09:20:00"), 300,
             sqlite3.Binary("1001;Café;3;100.00".encode()),
             sqlite3.Binary(b"300.0"), sqlite3.Binary(b"activa"),
             sqlite3.Binary(b"efectivo"), sqlite3.Binary(b"")))
        db.execute(
            "INSERT INTO ventas(fecha,hora,total,detalle) VALUES (?, '09:30:00', 5, ?)",
            (DESDE.isoformat(), sqlite3.Binary(b"\xff\xfe")))

    venta, = repo.listar()
    assert venta.detalle == [RenglonVenta("1001", "Café", 3, 100.0)]
    assert venta.hora == "09:20:00" and venta.monto_recibido == 300
    assert venta.estado == "activa" and venta.medio_pago == "efectivo"
    assert [v.id_venta for v in repo.listar_rango(DESDE, DESDE)] == [1]
    error, = repo.errores_lectura
    assert error["id"] == "2" and error["hora"] == "09:30:00"
    assert error["fecha"] == "28/02/2024" and "utf-8" in error["motivo"]
