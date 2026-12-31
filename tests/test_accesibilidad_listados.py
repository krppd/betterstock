from repositories.categoria_repositorio import CategoriaRepositorio
from repositories.cliente_repositorio import ClienteRepositorio
from repositories.movimiento_repositorio import MovimientoRepositorio
from repositories.producto_repositorio import ProductoRepositorio
from services.gestor_clientes import GestorClientes
from services.gestor_stock import GestorStock
from views.ventana_clientes import VentanaClientes
from views.ventana_productos import VentanaProductos


def test_buscadores_y_tablas_identificables_por_lector_de_pantalla(tmp_path):
    base = tmp_path / "accesibilidad.db"
    stock = GestorStock(
        ProductoRepositorio(base), MovimientoRepositorio(base), CategoriaRepositorio(base)
    )
    stock.inicializar()
    gestor = GestorClientes(ClienteRepositorio(base))
    gestor.inicializar()
    productos = VentanaProductos(stock)
    clientes = VentanaClientes(gestor)
    try:
        assert productos.ui.txtBuscar.accessibleName() == "Buscar productos"
        assert productos.ui.tblProductos.accessibleName() == "Listado de productos"
        assert clientes.ui.txtBuscar.accessibleName() == "Buscar clientes"
        assert clientes.ui.tblClientes.accessibleName() == "Listado de clientes"
        assert clientes.ui.tblClientes.columnCount() == 3
        assert not hasattr(clientes.ui, "tblCuenta")
        assert not hasattr(clientes.ui, "btnPago")
    finally:
        productos.deleteLater()
        clientes.deleteLater()
