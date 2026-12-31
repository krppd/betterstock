from __future__ import annotations

from models.cliente import Cliente
from repositories.cliente_repositorio import ClienteRepositorio
from services.excepciones import ErrorValidacion


class GestorClientes:
    def __init__(self, clientes: ClienteRepositorio) -> None:
        self._clientes = clientes

    def inicializar(self) -> None:
        self._clientes.inicializar()

    def listar_clientes(self, solo_activos: bool = True) -> list[Cliente]:
        clientes = self._clientes.listar()
        if solo_activos:
            clientes = [c for c in clientes if c.activo]
        return sorted(clientes, key=lambda c: c.nombre.casefold())

    def buscar_cliente(self, codigo: str) -> Cliente | None:
        return self._clientes.buscar(codigo)

    def buscar_clientes(self, texto: str) -> list[Cliente]:
        buscado = texto.strip().casefold()
        return [c for c in self.listar_clientes()
                if buscado in c.nombre.casefold() or buscado in c.identificador]

    def desactivar(self, codigo: str) -> None:
        if not self._clientes.desactivar(codigo):
            raise ErrorValidacion("No se encontró el cliente indicado.")

    def guardar_cliente(self, nombre: str, telefono: str = "", *, activo: bool = True,
                        codigo: str = "", doc_tipo: int | None = None, doc_nro: str | None = None,
                        cond_iva: int | None = None, email: str | None = None) -> Cliente:
        if self._clientes.existe_nombre(nombre, excluir=codigo):
            raise ErrorValidacion(f"Ya hay un cliente llamado '{nombre.strip()}'.")
        if codigo.strip():
            anterior = self._clientes.buscar(codigo)
            if anterior is None:
                raise ErrorValidacion("No se encontró el cliente indicado.")
            actualizado = Cliente(
                nombre, telefono=telefono, activo=activo, codigo=anterior.codigo,
                doc_tipo=anterior.doc_tipo if doc_tipo is None else doc_tipo,
                doc_nro=anterior.doc_nro if doc_nro is None else doc_nro,
                cond_iva=anterior.cond_iva if cond_iva is None else cond_iva,
                email=anterior.email if email is None else email)
            self._clientes.actualizar(actualizado)
            return actualizado
        return self._clientes.agregar(Cliente(
            nombre, telefono=telefono, activo=activo,
            doc_tipo=99 if doc_tipo is None else doc_tipo,
            doc_nro="" if doc_nro is None else doc_nro,
            cond_iva=5 if cond_iva is None else cond_iva,
            email="" if email is None else email))
