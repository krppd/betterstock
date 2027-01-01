from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
import sqlite3
from threading import Barrier

import pytest

from models.medio_pago import METODO_EFECTIVO, METODO_MP
from models.producto import Producto
from models.venta_registrada import PagoVenta
from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from repositories.venta_repositorio import VentaRepositorio
from services.estadisticas_ventas import EstadisticasVentas
from services.devoluciones import ServicioDevoluciones, cantidades_devueltas, registrar_devolucion
from services.excepciones import ErrorNegocio, ErrorValidacion
from services.gestor_stock import GestorStock
from services.gestor_ventas import GestorVentas


def _ventas(base, *, movimientos=None, ventas=None):
    stock = GestorStock(ProductoRepositorio(base), MovimientoRepositorio(movimientos or base),
                        CategoriaRepositorio(base))
    return stock, GestorVentas(stock, EstadisticasVentas(VentaRepositorio(ventas or base)))


def _estado(base):
    with closing(sqlite3.connect(base)) as db:
        return tuple(db.execute(f"SELECT * FROM {tabla} ORDER BY rowid").fetchall()
                     for tabla in ("productos", "movimientos", "ventas", "cuenta_movimientos",
                                    "sqlite_sequence"))


def _devoluciones(base):
    with closing(sqlite3.connect(base)) as db:
        return tuple(db.execute(f"SELECT * FROM {tabla} ORDER BY id").fetchall()
                     for tabla in ("devoluciones", "devolucion_items"))


@pytest.fixture
def caja(tmp_path):
    base = tmp_path / "caja.db"
    stock, ventas = _ventas(base)
    for codigo in ("A", "B"):
        stock.guardar_producto(Producto(codigo, codigo, precio_venta=20, stock_actual=2))
        ventas.agregar_producto(codigo, 1.125)
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("UPDATE productos SET promo_cantidad = 10, promo_precio = 7")
        db.execute("INSERT INTO cuenta_movimientos(fecha,cliente,tipo,importe) "
                   "VALUES('2026-01-01','12','cargo',150)")
    avisos = []
    stock.repositorio_productos.observar_cambios(lambda: avisos.append(_estado(base)))
    return base, stock, ventas, avisos


@pytest.mark.parametrize("sentencia", [
    "UPDATE ON productos WHEN NEW.codigo = 'B'",
    "INSERT ON movimientos WHEN NEW.codigo_producto = 'B'",
    "INSERT ON ventas",
])
@pytest.mark.parametrize("fallo", ["ABORT, 'prueba'", "IGNORE"])
def test_toda_escritura_del_cobro_es_obligatoria(caja, sentencia, fallo):
    base, _, ventas, avisos = caja
    with closing(sqlite3.connect(base)) as db:
        db.execute(f"CREATE TRIGGER fallo BEFORE {sentencia} BEGIN SELECT RAISE({fallo}); END")
    anterior = _estado(base)
    with pytest.raises(ErrorNegocio):
        ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)
    assert _estado(base) == anterior
    assert avisos == []
    assert ventas.venta.total == 45


def test_error_al_confirmar_revierte_incluso_el_comprobante(caja, motor, fallar_al_confirmar):
    base, _, ventas, avisos = caja
    anterior = _estado(base)
    fallar_al_confirmar(base, "INSERT ON ventas")
    with pytest.raises(ErrorNegocio) as fallo:
        ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)
    assert isinstance(fallo.value.__cause__, sqlite3.OperationalError)
    assert "FOREIGN KEY" in str(fallo.value.__cause__)
    assert _estado(base) == anterior
    assert avisos == []
    assert ventas.venta.total == 45


def test_commit_de_anulacion_fallido_no_repone_stock_ni_notifica(caja, fallar_al_confirmar):
    base, _, ventas, avisos = caja
    venta = ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)
    anterior = _estado(base)
    fallar_al_confirmar(base, "UPDATE OF estado ON ventas")
    with pytest.raises(ErrorNegocio) as fallo:
        ventas.anular(venta.referencia, date.today())
    assert isinstance(fallo.value.__cause__, sqlite3.OperationalError)
    assert "FOREIGN KEY" in str(fallo.value.__cause__)
    assert _estado(base) == anterior
    assert avisos == [anterior]


@pytest.mark.parametrize("cambio", [
    "DELETE FROM productos WHERE codigo='B'",
    "UPDATE productos SET stock_actual=1.124 WHERE codigo='B'",
])
def test_el_cobro_revalida_el_carrito_antes_de_confirmarlo(caja, cambio):
    base, _, ventas, avisos = caja
    with closing(sqlite3.connect(base)) as db, db:
        db.execute(cambio)
    anterior = _estado(base)
    with pytest.raises(ErrorNegocio, match="stock|producto"):
        ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)
    assert _estado(base) == anterior
    assert avisos == []


def test_cobro_mixto_usa_una_transaccion_y_avisa_con_la_venta_visible(caja, motor, monkeypatch):
    base, _, ventas, avisos = caja
    trazas = []
    conectar = sqlite3.connect

    def rastrear(*args, **kwargs):
        db = conectar(*args, **kwargs)
        traza = []
        db.set_trace_callback(traza.append)
        trazas.append(traza)
        return db

    with monkeypatch.context() as m:
        m.setattr(sqlite3, "connect", rastrear)
        recibo = ventas.cobrar(date.today(), pagos=(
            PagoVenta(METODO_EFECTIVO, 20, recibido=50), PagoVenta(METODO_MP, 25)))
    if motor == "rust":
        assert len(trazas) == 1
        assert [s for s in trazas[0] if s.startswith(("BEGIN", "COMMIT", "ROLLBACK"))] == []
    else:
        assert len(trazas) == 2
        assert [s for s in trazas[0] if s.startswith(("BEGIN", "COMMIT", "ROLLBACK"))] == [
            "BEGIN IMMEDIATE", "COMMIT"]
    assert recibo.vuelto == 30
    assert avisos == [_estado(base)]
    _, movimientos, ventas_db, deuda, _ = avisos[0]
    assert (len(movimientos), len(ventas_db), len(deuda)) == (2, 1, 1)
    with closing(conectar(base)) as db:
        assert db.execute("SELECT stock_actual, promo_cantidad, promo_precio FROM productos"
                          ).fetchall() == [(0.875, 10, 7)] * 2


def test_el_comodin_solo_no_genera_movimientos_ni_avisos(caja):
    base, _, ventas, avisos = caja
    ventas.nueva_venta()
    ventas.agregar_comodin("Ejemplo", 2, 3)
    ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)
    assert avisos == []
    assert _estado(base)[1] == []
    assert len(_estado(base)[2]) == 1


def test_movimiento_con_conexion_prestada_no_confirma_ni_cierra(caja, motor):
    base, stock, _, avisos = caja
    anterior = _estado(base)
    with closing(sqlite3.connect(base)) as db:
        with pytest.raises(ErrorNegocio, match="transacción"):
            stock.registrar_ajuste("A", 1, date.today(), conexion=db)
        assert not db.in_transaction
        if motor == "rust":
            db.execute("BEGIN IMMEDIATE")
            with pytest.raises(ErrorNegocio, match="transacción"):
                stock.registrar_ajuste("A", 1, date.today(), conexion=db)
            db.rollback()
        else:
            db.execute("BEGIN IMMEDIATE")
            stock.registrar_ajuste("A", 1, date.today(), conexion=db)
            assert db.execute(
                "SELECT stock_actual FROM productos WHERE codigo='A'").fetchone() == (1,)
            assert db.in_transaction and _estado(base) == anterior
            db.rollback()
    assert _estado(base) == anterior and avisos == []


@pytest.mark.parametrize("otro", ["movimientos", "ventas"])
def test_no_mezcla_archivos_de_bases_distintas(caja, otro):
    base, _, _, _ = caja
    _, ventas = _ventas(base, **{otro: base.with_name("otra.db")})
    ventas.agregar_producto("A")
    anterior = _estado(base)
    with pytest.raises(ErrorNegocio, match="misma base"):
        ventas.cobrar(date.today())
    assert _estado(base) == anterior


def test_dos_cajas_no_pueden_vender_las_mismas_unidades(caja):
    base, _, _, _ = caja
    inicio = Barrier(2)

    def cobrar():
        _, ventas = _ventas(base)
        ventas.agregar_producto("A", 2)
        inicio.wait(timeout=5)
        try:
            ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)
        except ErrorNegocio as error:
            assert "stock" in str(error)
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = [pool.submit(cobrar) for _ in range(2)]
        assert sum(f.result() for f in resultados) == 1
    _, movimientos, comprobantes, _, _ = _estado(base)
    assert len(movimientos) == len(comprobantes) == 1


@pytest.mark.parametrize("medio, pagos", [
    ("fiado", ""),
    ("mixto", 'P1:[{"medio":"efectivo","importe":4},{"medio":"fiado","importe":16}]'),
    ("efectivo", 'P1:[{"medio":" Fiado ","importe":20}]'),
])
def test_una_venta_historica_con_deuda_solo_se_puede_consultar(caja, medio, pagos, monkeypatch):
    from views.ventana_detalle_venta import VentanaDetalleVenta

    base, _, ventas, avisos = caja
    hoy = date.today()
    with closing(sqlite3.connect(base)) as db, db:
        db.execute(
            "INSERT INTO ventas(fecha,hora,total,detalle,medio_pago,cliente,pagos)"
            " VALUES (?, '12:00:00',20,'A;Ficticio;1;20.00;21;0',?,'12',?)",
            (hoy.isoformat(), medio, pagos))
    venta, = VentaRepositorio(base).listar()
    assert venta.cliente == "12" and venta.requiere_cuenta
    assert "Mensual" in ventas.motivo_bloqueo_anulacion(venta)
    ventana = VentanaDetalleVenta(venta)
    assert "Mensual" in ventana.ui.lblAyuda.text()
    assert not ventana.ui.btnAnular.isEnabled() and not ventana.ui.btnDevolucion.isEnabled()
    mensajes = []
    monkeypatch.setattr(ventana, "mostrar_advertencia", lambda _, msg: mensajes.append(msg))
    ventana.anular_venta()
    ventana.devolucion_parcial()
    assert len(mensajes) == 2 and all("Mensual" in m for m in mensajes)
    anterior = _estado(base)
    servicio = ServicioDevoluciones(base)
    monkeypatch.setattr(servicio._codigos, "buscar_activo_por_codigo", lambda _: object())
    for clave in (venta.identificador, venta.id_venta):
        with pytest.raises(ErrorValidacion, match="Mensual"):
            ventas.anular(clave, hoy)
        with pytest.raises(ErrorValidacion, match="Mensual"):
            registrar_devolucion(clave, {"A": 1}, motivo="Prueba", base=base)
        with pytest.raises(ErrorValidacion, match="Mensual"):
            servicio.registrar_con_codigo(clave, {"A": 1}, "caja", "Prueba", "ficticio")
    with pytest.raises(ValueError, match="Mensual"):
        VentaRepositorio(base).actualizar(venta)
    assert _estado(base) == anterior
    assert avisos == []
    with closing(sqlite3.connect(base)) as db:
        assert db.execute("SELECT COUNT(*) FROM devoluciones").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM devolucion_items").fetchone() == (0,)


def test_anular_efectivo_elige_el_ticket_aun_si_coincide_la_hora(caja):
    base, _, ventas, avisos = caja
    hoy = date.today()
    with closing(sqlite3.connect(base)) as db, db:
        db.executemany(
            "INSERT INTO ventas(fecha,hora,total,detalle,medio_pago,cliente)"
            " VALUES (?, '12:00:00',20,'A;Ficticio;1;20.00;21;0',?,'12')",
            [(hoy.isoformat(), m) for m in ("fiado", "efectivo")])
    historica, efectivo = VentaRepositorio(base).listar()
    anterior = _estado(base)
    with pytest.raises(ErrorValidacion, match="varias ventas"):
        ventas.anular(efectivo.identificador, hoy)
    with pytest.raises(ErrorValidacion, match="Mensual"):
        ventas.anular(historica.referencia, hoy)
    assert _estado(base) == anterior
    ventas.anular(efectivo.referencia, hoy)
    actual = _estado(base)
    assert avisos == [actual]
    assert actual[2][0] == anterior[2][0] and actual[3] == anterior[3]
    assert VentaRepositorio(base).buscar(efectivo.referencia).anulada


def test_anulacion_en_efectivo_revierte_las_entradas_si_falla_el_cambio_de_estado(caja):
    base, _, ventas, avisos = caja
    venta = ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)
    with closing(sqlite3.connect(base)) as db:
        db.execute("CREATE TRIGGER fallo BEFORE UPDATE ON ventas BEGIN SELECT RAISE(IGNORE); END")
    anterior = _estado(base)
    with pytest.raises(ErrorNegocio):
        ventas.anular(venta.identificador, date.today())
    assert _estado(base) == anterior
    assert avisos == [anterior]


@pytest.mark.parametrize("sentencia", [
    "INSERT ON devoluciones", "INSERT ON devolucion_items", "UPDATE ON productos",
    "INSERT ON movimientos WHEN NEW.codigo_producto='B'",
])
def test_devolucion_revierte_si_sqlite_ignora_una_escritura(caja, sentencia):
    base, _, ventas, _ = caja
    venta = ventas.cobrar(date.today(), medio_pago="credito")
    with closing(sqlite3.connect(base)) as db:
        db.execute(f"CREATE TRIGGER fallo BEFORE {sentencia} BEGIN SELECT RAISE(IGNORE); END")
    anterior = _estado(base)
    with pytest.raises(ErrorNegocio):
        registrar_devolucion(venta.referencia, {"A": 1, "B": 1}, motivo="Prueba", base=base)
    assert _estado(base) == anterior
    with closing(sqlite3.connect(base)) as db:
        assert not db.execute("SELECT * FROM devoluciones").fetchall()
        assert not db.execute("SELECT * FROM devolucion_items").fetchall()


def test_commit_de_devolucion_fallido_revierte_cabecera_detalles_y_stock(caja, fallar_al_confirmar):
    base, _, ventas, avisos = caja
    venta = ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)
    anterior = _estado(base)
    fallar_al_confirmar(base, "INSERT ON movimientos WHEN NEW.codigo_producto='B'")
    with pytest.raises(ErrorNegocio, match="guardar la devolución") as fallo:
        registrar_devolucion(venta.referencia, {"A": 1, "B": 1}, motivo="Prueba", base=base)
    assert isinstance(fallo.value.__cause__, sqlite3.OperationalError)
    assert "FOREIGN KEY" in str(fallo.value.__cause__)
    assert _estado(base) == anterior
    assert _devoluciones(base) == ([], [])
    assert avisos == [anterior]


def test_la_transaccion_de_devolucion_no_ejecuta_el_iterador_python(caja):
    base, _, ventas, _ = caja
    venta = ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)

    def lineas():
        yield ("A", .125)
        with closing(sqlite3.connect(base, timeout=0)) as db:
            db.execute("BEGIN IMMEDIATE")
            db.rollback()
        yield ("B", 1)

    dev = registrar_devolucion(venta.referencia, lineas(), motivo="Prueba", base=base)
    assert dev.total == 22.5
    assert cantidades_devueltas(venta.referencia, base) == {"A": .125, "B": 1}


def test_cantidades_devueltas_no_ignora_una_conexion_prestada(caja):
    base, _, ventas, _ = caja
    venta = ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)
    with closing(sqlite3.connect(base)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE productos SET stock_actual=7 WHERE codigo='A'")
        with pytest.raises(ErrorNegocio, match="transacción"):
            cantidades_devueltas(venta.referencia, base, conexion=db)
        assert db.in_transaction
        assert db.execute("SELECT stock_actual FROM productos WHERE codigo='A'").fetchone() == (7,)
        db.rollback()
    assert _devoluciones(base) == ([], [])


@pytest.mark.parametrize("saldo", [999999.999, "ilegible", b"\xff", -1, float("inf")])
def test_restitucion_invalida_revierte_incluso_los_items_anteriores(caja, saldo):
    base, _, ventas, _ = caja
    venta = ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("UPDATE productos SET stock_actual=? WHERE codigo='B'", (saldo,))
    anterior = _estado(base)
    with pytest.raises(ErrorValidacion, match="stock"):
        registrar_devolucion(venta.referencia, {"A": 1, "B": .001}, motivo="Prueba", base=base)
    assert _estado(base) == anterior
    assert _devoluciones(base) == ([], [])


def test_devolver_milesimas_usa_la_misma_cantidad_en_stock_detalle_y_total(caja):
    base, _, ventas, _ = caja
    venta = ventas.cobrar(date.today(), medio_pago=METODO_EFECTIVO)
    anterior = _estado(base)
    with pytest.raises(ErrorValidacion, match="cantidad"):
        registrar_devolucion(venta.referencia, {"A": .0004}, motivo="Prueba", base=base)
    assert _estado(base) == anterior
    assert _devoluciones(base) == ([], [])
    dev = registrar_devolucion(venta.referencia, {"A": .0005}, motivo="Prueba", base=base)
    assert dev.total == .02
    assert dev.items[0].cantidad == .001
    assert cantidades_devueltas(venta.referencia, base) == {"A": .001}
    with closing(sqlite3.connect(base)) as db:
        assert db.execute("SELECT stock_actual FROM productos WHERE codigo='A'").fetchone() == (.876,)
        assert db.execute("SELECT cantidad FROM movimientos WHERE tipo='Entrada'").fetchall() == [(.001,)]
        assert db.execute("SELECT cantidad,subtotal FROM devolucion_items").fetchall() == [(.001, .02)]


@pytest.mark.parametrize("operaciones", [
    ("anular", "anular"), ("devolver", "devolver"), ("devolver", "anular"),
])
def test_dos_cajas_no_reponen_dos_veces_las_mismas_unidades(caja, operaciones):
    base, _, ventas, _ = caja
    hoy = date.today()
    venta = ventas.cobrar(hoy, medio_pago=METODO_EFECTIVO)
    inicio = Barrier(2)

    def ejecutar(operacion):
        _, otra = _ventas(base)
        inicio.wait(timeout=5)
        try:
            if operacion == "anular":
                otra.anular(venta.referencia, hoy)
            else:
                registrar_devolucion(venta.referencia, {"A": 1.125}, motivo="Cambio", base=base)
        except ErrorValidacion as error:
            assert any(texto in str(error) for texto in ("anulada", "más cantidad", "devoluciones"))
            return None
        return operacion

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(ejecutar, operaciones))
    assert resultados.count(None) == 1
    anulada = "anular" in resultados
    assert VentaRepositorio(base).buscar(venta.referencia).anulada is anulada
    assert cantidades_devueltas(venta.referencia, base) == ({} if anulada else {"A": 1.125})
    with closing(sqlite3.connect(base)) as db:
        assert db.execute("SELECT codigo, stock_actual FROM productos ORDER BY codigo").fetchall() == [
            ("A", 2), ("B", 2 if anulada else .875)]
        assert db.execute("SELECT COUNT(*) FROM movimientos WHERE tipo='Entrada'").fetchone() == (
            2 if anulada else 1,)


@pytest.mark.parametrize("operacion", ["gestor", "marcar", "actualizar", "aviso"])
def test_no_se_anula_una_venta_que_ya_tiene_devoluciones(caja, operacion):
    base, _, ventas, avisos = caja
    hoy = date.today()
    venta = ventas.cobrar(hoy, medio_pago=METODO_EFECTIVO)
    registrar_devolucion(venta.referencia, {"A": .125}, motivo="Cambio", base=base)
    anterior = _estado(base), _devoluciones(base)
    repo = VentaRepositorio(base)
    if operacion == "aviso":
        assert "devoluciones" in ventas.motivo_bloqueo_anulacion(venta)
    elif operacion == "gestor":
        with pytest.raises(ErrorValidacion, match="devoluciones"):
            ventas.anular(venta.referencia, hoy)
    elif operacion == "marcar":
        with pytest.raises(ValueError, match="devoluciones"):
            repo.marcar_anulada(venta.id_venta)
    else:
        venta.anular()
        with pytest.raises(ValueError, match="devoluciones"):
            repo.actualizar(venta)
    assert (_estado(base), _devoluciones(base)) == anterior
    assert len(avisos) == 1
    assert EstadisticasVentas(repo).resumen(hoy, hoy).total == 42.5


def test_una_devolucion_anulada_no_bloquea_la_anulacion_de_venta(caja):
    base, _, ventas, _ = caja
    hoy = date.today()
    venta = ventas.cobrar(hoy, medio_pago=METODO_EFECTIVO)
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("INSERT INTO devoluciones(venta_id,fecha,hora,total,anulada)"
                   " VALUES(?,?,'12:00:00',10,1)", (venta.id_venta, hoy.isoformat()))
    assert ventas.motivo_bloqueo_anulacion(venta) == ""
    ventas.anular(venta.referencia, hoy)
    assert VentaRepositorio(base).buscar(venta.referencia).anulada
    assert len(_devoluciones(base)[0]) == 1
