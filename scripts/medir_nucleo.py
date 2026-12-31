
import argparse
from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from models.producto import Producto
from models.turno import Turno
from models.venta import Venta
from models.venta_registrada import PagoVenta, RenglonVenta, VentaRegistrada
from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.cierre_repositorio import CierreRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from repositories.sqlite import conectar
from repositories.turno_repositorio import TurnoRepositorio
from repositories.venta_repositorio import VentaRepositorio
from services.cierre_caja import ServicioCierre
from services.estadisticas_ventas import EstadisticasVentas
from services.gestor_stock import GestorStock
from services.gestor_ventas import GestorVentas
from services.recuento import ServicioRecuento
from services.turnos import ServicioTurnos

DIA = date(2026, 10, 1)
PASADAS = 7


def medir(nombre, n, operacion, validar, repeticiones=1):
    tiempos = []
    for i in range(PASADAS + 1):
        inicio = perf_counter_ns()
        for _ in range(repeticiones):
            resultado = operacion(i)
        tiempo = (perf_counter_ns() - inicio) / repeticiones / 1_000_000
        if not validar(resultado):
            raise ValueError(f"Resultado inesperado en {nombre}: {resultado!r}")
        if i:
            tiempos.append(tiempo)
    print(f"{nombre:16} {n:6d}  {median(tiempos):10.3f} ms", flush=True)


def medir_stock(base, n):
    stock = GestorStock(ProductoRepositorio(base), MovimientoRepositorio(base),
                        CategoriaRepositorio(base))
    ventas = GestorVentas(stock, EstadisticasVentas(VentaRepositorio(base)))
    with closing(conectar(base)) as db, db:
        db.executemany("INSERT INTO productos(codigo,nombre,stock_actual,precio_venta) "
                       "VALUES(?,?,20,20)", [(str(i), f"Producto {i}") for i in range(n)])
    for producto in stock.listar_productos():
        ventas.venta.agregar_cantidad(producto, .125)
    medir("cobro", n, lambda _: ventas.cobrar(DIA, medio_pago="efectivo"), lambda r: r.total == n * 2.5)
    with closing(sqlite3.connect(base)) as db:
        if db.execute("SELECT COUNT(*) FROM productos WHERE stock_actual=19").fetchone() != (n,):
            raise ValueError("Saldo incorrecto después del cobro")
    servicio = ServicioRecuento(stock)
    entradas = [{str(i): cantidad for i in range(n)} for cantidad in ("1,375", "0,25")]
    if hasattr(servicio, "preparar"):
        medir("preparar", n, lambda i: servicio.preparar(entradas[i % 2]), lambda r: len(r) == n)
    medir("recuento", n, lambda i: servicio.aplicar(entradas[i % 2], DIA), lambda r: len(r) == n)
    with closing(sqlite3.connect(base)) as db:
        if (db.execute("SELECT COUNT(*) FROM movimientos").fetchone() != (16 * n,)
                or db.execute("SELECT COUNT(*) FROM ventas").fetchone() != (8,)
                or db.execute("SELECT COUNT(*) FROM productos WHERE stock_actual=0.25").fetchone() != (n,)
                or db.execute("PRAGMA integrity_check").fetchone() != ("ok",)):
            raise ValueError("El historial o el stock final no coincide")


def medir_lecturas(base, n):
    venta = Venta()
    for i in range(n):
        venta.agregar_cantidad(Producto(str(i), "Prueba", precio_venta=20), .125)
    venta.descuento_global = 10
    venta.recargo = 20
    medir("total carrito", n, lambda _: venta.total, lambda t: t == round(2.7 * n, 2),
          max(10, 10000 // n))
    registro = VentaRegistrada(
        DIA, "10:00:00", 20, [RenglonVenta("1", "Ejemplo", 2.5, 8)],
        pagos=(PagoVenta("efectivo", 12), PagoVenta("transferencia", 8))).to_dict()
    with closing(conectar(base)) as db, db:
        db.executemany(
            "INSERT INTO ventas(fecha,hora,total,detalle,medio_pago,pagos) "
            "VALUES(?, '10:00:00',20,?, 'mixto',?)",
            [(DIA.isoformat(), registro["detalle"], registro["pagos"])] * n)
    repositorio = VentaRepositorio(base)
    estadisticas = EstadisticasVentas(repositorio)
    cierre = ServicioCierre(estadisticas, CierreRepositorio(base))
    turnos = ServicioTurnos(TurnoRepositorio(base), repositorio)
    turno = Turno(DIA, "09:00:00", "Prueba", 100, DIA, "15:00:00", estado=Turno.ESTADO_CERRADO)
    medir("arqueo día", n, lambda _: cierre.arqueo(DIA), lambda r: r.efectivo_esperado == 12 * n)
    medir("arqueo turno", n, lambda _: turnos.arqueo(turno),
          lambda r: r.efectivo_esperado == 100 + 12 * n)
    medir("estadísticas", n, lambda _: estadisticas.resumen(DIA, DIA),
          lambda r: r.total == 20 * n and r.unidades == n * 2.5)
    medir("ranking", n, lambda _: estadisticas.mas_vendidos(DIA, DIA),
          lambda r: r[0].unidades == n * 2.5)
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("INSERT INTO devoluciones(venta_id,fecha,hora,total) "
                   "SELECT id, fecha, '12:00:00', 2 FROM ventas")
        db.execute("INSERT INTO devolucion_items(devolucion_id,codigo_producto,cantidad,"
                   "precio_unitario,subtotal) SELECT id, '1', 0.25, 8, 2 FROM devoluciones")

    def panel(_):
        if hasattr(estadisticas, "informe"):
            informe = estadisticas.informe(DIA, DIA)
            return informe.resumen, informe.total_por_dia(), informe.recientes(4), informe.productos[:4]
        return (estadisticas.resumen(DIA, DIA), estadisticas.total_por_dia(DIA, DIA),
                estadisticas.ventas_del_periodo(DIA, DIA)[:4],
                estadisticas.mas_vendidos(DIA, DIA, 4))

    medir("panel con devol.", n, panel,
          lambda r: (r[0].total == 18 * n and r[1] == [(DIA, 18 * n)]
                     and len(r[2]) == min(4, n) and r[3][0].unidades == 2.25 * n))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grupo", choices=("stock", "lecturas", "todo"), default="todo")
    parser.add_argument("--filas", type=int, nargs="+", default=[1, 100, 1000])
    args = parser.parse_args()
    for n in args.filas:
        if n < 1:
            parser.error("La cantidad de filas debe ser positiva")
        with TemporaryDirectory() as directorio:
            if args.grupo != "lecturas":
                medir_stock(Path(directorio) / "stock.db", n)
            if args.grupo != "stock":
                medir_lecturas(Path(directorio) / "ventas.db", n)


if __name__ == "__main__":
    main()
