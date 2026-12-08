from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.cliente_repositorio import ClienteRepositorio
from repositories.cuenta_repositorio import CuentaRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from services.gestor_fiado import GestorFiado
from services.gestor_stock import GestorStock
from views.ventana_clientes import VentanaClientes
from views.ventana_productos import VentanaProductos


def test_buscadores_y_tablas_identificables_por_lector_de_pantalla(tmp_path):
    base = tmp_path / "accesibilidad.db"
    stock = GestorStock(
        ProductoRepositorio(base), MovimientoRepositorio(base), CategoriaRepositorio(base)
    )
    stock.inicializar()
    fiado = GestorFiado(ClienteRepositorio(base), CuentaRepositorio(base))
    fiado.inicializar()
    productos = VentanaProductos(stock)
    clientes = VentanaClientes(fiado)
    try:
        assert productos.ui.txtBuscar.accessibleName() == "Buscar productos"
        assert productos.ui.tblProductos.accessibleName() == "Listado de productos"
        assert clientes.ui.txtBuscar.accessibleName() == "Buscar clientes"
        assert clientes.ui.tblClientes.accessibleName() == "Listado de clientes"
        assert clientes.ui.tblCuenta.accessibleName() == "Movimientos de la cuenta del cliente"
    finally:
        productos.deleteLater()
        clientes.deleteLater()
