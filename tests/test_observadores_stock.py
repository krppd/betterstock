from models.producto import Producto
from repositories.producto_repositorio import ProductoRepositorio


def test_un_observador_fallido_no_invalida_el_commit_ni_el_resto(tmp_path, caplog):
    productos = ProductoRepositorio(tmp_path / "stock.db")
    productos.inicializar()
    notificaciones = []

    def fallar():
        raise RuntimeError("observador no disponible")

    desconectar = productos.observar_cambios(fallar)
    productos.observar_cambios(lambda: notificaciones.append(productos.buscar("1")))
    productos.guardar(Producto(codigo="1", nombre="Pan"))
    assert "observador no disponible" in caplog.text
    assert notificaciones[0].nombre == "Pan"
    desconectar()
    caplog.clear()
    productos.eliminar("1")
    assert notificaciones[-1] is None
    assert not caplog.records
