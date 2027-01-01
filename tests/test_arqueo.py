import sqlite3
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal

import pytest

from models.caja_movimiento import CajaMovimiento
from models.turno import Turno
from models.venta_registrada import PagoVenta, VentaRegistrada
from repositories.caja_movimiento_repositorio import CajaMovimientoRepositorio
from repositories.turno_repositorio import TurnoRepositorio
from repositories.venta_repositorio import VentaRepositorio
from services.arqueo import calcular
from services.caja import ServicioCaja
from services.turnos import ServicioTurnos
from utils import nucleo

DIA = date(2026, 1, 2)


def test_arqueo_suma_solo_lo_cobrado_y_resta_el_efectivo_devuelto(motor):
    venta = VentaRegistrada(DIA, "09:00:00", 30, [], pagos=(
        PagoVenta("efectivo", 5.05, recibido=20), PagoVenta("credito", 10),
        PagoVenta("fiado", 14.95)))
    caja = [
        CajaMovimiento(DIA, "09:00:01", "ingreso", "Apertura", 100, categoria="APERTURA"),
        CajaMovimiento(DIA, "09:00:02", "ingreso", "Otro", .10),
        CajaMovimiento(DIA, "09:00:03", "egreso", "Compra", .05),
        CajaMovimiento(DIA, "09:00:04", "egreso", "Error", 500, anulado=True),
    ]
    dev = [(20, "mixto", [1, 2.05]), (5, "credito", [])]
    turno = calcular([venta], caja, dev, con_fondo=True)
    assert turno.medios.importes == {"efectivo": Decimal("2.05"), "credito": Decimal("10.00")}
    assert turno.ventas_efectivo == 5.05
    assert turno.devoluciones == 25
    assert calcular([venta], caja, dev).medios.efectivo == 102.05


@pytest.mark.parametrize("importe", [.005, 1.005, 2.675, 1234.56, 499_999_999_950.99, 1e18])
def test_centavos_de_ventas_sin_medio(motor, importe):
    ventas = [VentaRegistrada(DIA, "12:00", importe, []) for _ in range(3)]
    importe_decimal = Decimal(str(importe)).quantize(Decimal(".01"), rounding="ROUND_HALF_UP")
    assert calcular(ventas, [], []).medios.total_exacto() == importe_decimal * 3


def test_un_error_del_motor_no_da_un_arqueo_vacio(monkeypatch):
    class Fallo:
        @staticmethod
        def arqueo_calcular(*_):
            raise RuntimeError("fallo de cálculo")

    monkeypatch.setattr(nucleo, "nativo", Fallo)
    with pytest.raises(RuntimeError, match="fallo de cálculo"):
        calcular([], [], [])


def test_turno_nocturno_aplica_los_mismos_limites_a_caja_y_ventas(motor, tmp_path):
    base = tmp_path / "caja.db"
    ventas = VentaRepositorio(base)
    caja = ServicioCaja(CajaMovimientoRepositorio(base))
    turnos = ServicioTurnos(TurnoRepositorio(base), ventas, caja)
    manana = DIA + timedelta(days=1)
    turno = Turno(DIA, "20:00:00", "Prueba", 50, manana, "06:00:00", estado=Turno.ESTADO_CERRADO)
    for dia, hora in [(DIA, "19:59:59"), (DIA, "20:00:00"),
                      (manana, "05:59:59"), (manana, "06:00:00")]:
        ventas.agregar(VentaRegistrada(dia, hora, 10, [], medio_pago="efectivo"))
        caja.registrar("egreso", "Prueba", 2, fecha=dia, hora=hora)
    assert [m.hora for m in caja.listar_del_turno(turno)] == ["20:00:00", "05:59:59"]
    resumen = turnos.arqueo(turno)
    assert resumen.cantidad_ventas == 2
    assert resumen.efectivo_esperado == 66


def test_total_del_periodo_incluye_otros_medios_y_descuenta_devoluciones(tmp_path):
    base = tmp_path / "caja.db"
    ventas = VentaRepositorio(base)
    ventas.agregar(VentaRegistrada(DIA, "09:00:00", 40, [], medio_pago="efectivo"))
    ventas.agregar(VentaRegistrada(DIA, "09:00:05", 70, [], medio_pago="transferencia"))
    ServicioCaja(CajaMovimientoRepositorio(base)).registrar("egreso", "Compra", 5, fecha=DIA)
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("INSERT INTO devoluciones(venta_id,fecha,hora,total) VALUES(1,?,'12:00:00',10)",
                   (DIA.isoformat(),))
    periodo = nucleo.nativo.arqueo_periodo(str(base), DIA.isoformat(), DIA.isoformat())
    assert periodo["total"] == 95
    assert periodo["devoluciones"] == 10
    assert periodo["medios"] == {"efectivo": 2500, "transferencia": 7000}
