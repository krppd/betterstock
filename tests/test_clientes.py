from contextlib import closing
import sqlite3

import pytest

from models.cliente import Cliente
from models.venta_registrada import VentaRegistrada
from repositories.cliente_repositorio import ClienteRepositorio
from services.excepciones import ErrorValidacion
from services.gestor_clientes import GestorClientes
from views.formulario_cliente import FormularioCliente
from views.ventana_clientes import VentanaClientes


@pytest.fixture
def clientes(tmp_path):
    base = tmp_path / "clientes.db"
    servicio = GestorClientes(ClienteRepositorio(base))
    servicio.inicializar()
    return base, servicio


def test_clientes_validacion_busqueda_y_baja(clientes):
    _, servicio = clientes
    with pytest.raises(ValueError, match="obligatorio"):
        Cliente("   ")
    juan = servicio.guardar_cliente(" Juan ", "111")
    with pytest.raises(ErrorValidacion, match="Ya hay"):
        servicio.guardar_cliente("juan")
    ana = servicio.guardar_cliente("Ana")
    assert [c.nombre for c in servicio.listar_clientes()] == ["Ana", "Juan"]
    assert servicio.buscar_clientes("uaN")[0].telefono == "111"
    assert servicio.buscar_clientes(ana.identificador)[0].nombre == "Ana"
    servicio.desactivar(juan.identificador)
    assert not servicio.buscar_cliente(juan.identificador).activo
    assert [c.nombre for c in servicio.listar_clientes()] == ["Ana"]
    assert len(servicio.listar_clientes(solo_activos=False)) == 2
    with pytest.raises(ErrorValidacion):
        servicio.desactivar("99")


def test_editar_y_desactivar_desde_free_conserva_columnas_e_historial(clientes, monkeypatch):
    base, servicio = clientes
    with closing(sqlite3.connect(base)) as db, db:
        db.execute("ALTER TABLE clientes ADD COLUMN adicional TEXT DEFAULT 'sin cambios'")
        db.execute("INSERT INTO clientes(nombre, telefono, limite, doc_tipo, doc_nro, cond_iva, email)"
                   " VALUES ('Ejemplo','000',999999999.99,96,'00000001',6,'a@example.org')")
        db.execute("INSERT INTO cuenta_movimientos(fecha,cliente,tipo,importe)"
                   " VALUES ('2026-01-01','1','cargo',251.25)")
        historial = db.execute("SELECT * FROM cuenta_movimientos").fetchall()

    conexiones = sqlite3.connect
    sql = []

    def conectar(*args, **kwargs):
        db = conexiones(*args, **kwargs)
        db.set_trace_callback(sql.append)
        return db

    monkeypatch.setattr(sqlite3, "connect", conectar)
    vista = VentanaClientes(servicio)
    assert vista.ui.tblClientes.item(0, 1).text() == "Ejemplo"
    formulario = FormularioCliente(servicio, servicio.buscar_cliente("1"))
    assert not hasattr(formulario, "spnLimite")
    formulario.txtTelefono.setText("123")
    formulario.guardar()
    assert formulario.result() == formulario.DialogCode.Accepted
    servicio.guardar_cliente("Modificado", "123", codigo="1")
    servicio.desactivar("1")
    assert not any("cuenta_movimientos" in s.casefold() or "limite" in s.casefold()
                   for s in sql if s.lstrip().upper().startswith(("SELECT", "UPDATE", "INSERT", "DELETE")))
    with closing(conexiones(base)) as db:
        assert db.execute("SELECT * FROM cuenta_movimientos").fetchall() == historial
        assert db.execute(
            "SELECT nombre,telefono,activo,limite,doc_tipo,doc_nro,cond_iva,email,adicional FROM clientes"
        ).fetchone() == ("Modificado", "123", 0, 999999999.99, 96, "00000001", 6, "a@example.org",
                         "sin cambios")
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    vista.deleteLater()
    formulario.deleteLater()


def test_venta_vieja_sin_cliente_se_lee():
    venta = VentaRegistrada.from_dict({
        "fecha": "01/10/2026", "hora": "10:00:00", "total": "100.00",
        "detalle": "1;Algo;2;50.00;21.0;0", "descuento_global": "0",
        "recargo": "0", "monto_recibido": "100.00", "vuelto": "0.00",
        "estado": "activa", "medio_pago": "efectivo", "datos_pago": "",
        "usuario": "admin",
    })
    assert venta.cliente == ""
