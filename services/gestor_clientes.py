from __future__ import annotations

from models.cliente import Cliente
from repositories.cliente_repositorio import ClienteRepositorio
from repositories.sqlite import ruta_db
from services.excepciones import ErrorValidacion
from utils import nucleo


class GestorClientes:
    def __init__(self, clientes: ClienteRepositorio) -> None:
        self._clientes = clientes

    def inicializar(self) -> None:
        self._clientes.inicializar()

    def listar_clientes(self, solo_activos: bool = True) -> list[Cliente]:
        return [Cliente.from_dict(fila) for fila in nucleo.nativo.clientes_listar(
            str(ruta_db(self._clientes.ruta_archivo)), solo_activos)]

    def buscar_cliente(self, codigo: str) -> Cliente | None:
        return self._clientes.buscar(codigo)

    def buscar_clientes(self, texto: str) -> list[Cliente]:
        return [Cliente.from_dict(fila) for fila in nucleo.nativo.clientes_buscar(
            str(ruta_db(self._clientes.ruta_archivo)), texto)]

    def desactivar(self, codigo: str) -> None:
        if not self._clientes.desactivar(codigo):
            raise ErrorValidacion("No se encontró el cliente indicado.")

    def guardar_cliente(self, nombre: str, telefono: str = "", *, activo: bool = True,
                        codigo: str = "", doc_tipo: int | None = None, doc_nro: str | None = None,
                        cond_iva: int | None = None, email: str | None = None) -> Cliente:
        datos = nucleo.nativo.cliente_guardar(
            str(ruta_db(self._clientes.ruta_archivo)),
            {
                "nombre": nombre,
                "telefono": telefono,
                "activo": activo,
                "codigo": codigo,
                "doc_tipo": doc_tipo,
                "doc_nro": doc_nro,
                "cond_iva": cond_iva,
                "email": email,
            })
        return Cliente.from_dict(datos)
