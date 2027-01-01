from __future__ import annotations

from pathlib import Path

from config import DATA_DIR
from models.cliente import Cliente
from repositories.sqlite import ruta_db
from utils import nucleo


def datos_cliente(cliente: Cliente, *, incluir_codigo: bool = False) -> dict:
    datos = {
        "nombre": cliente.nombre,
        "telefono": cliente.telefono,
        "activo": cliente.activo,
        "doc_tipo": cliente.doc_tipo,
        "doc_nro": cliente.doc_nro,
        "cond_iva": cliente.cond_iva,
        "email": cliente.email,
    }
    if incluir_codigo:
        datos["codigo"] = str(cliente.codigo or "")
    return datos


class ClienteRepositorio:
    def __init__(self, ruta_archivo: str | Path = DATA_DIR / "clientes.csv") -> None:
        self._ruta_archivo = Path(ruta_archivo)

    @property
    def ruta_archivo(self) -> Path:
        return self._ruta_archivo

    @property
    def columnas(self) -> tuple[str, ...]:
        return Cliente.COLUMNAS

    def inicializar(self) -> None:
        nucleo.nativo.db_inicializar(str(ruta_db(self._ruta_archivo)))

    def listar(self) -> list[Cliente]:
        clientes: list[Cliente] = []
        for fila in nucleo.nativo.cliente_listar(
                str(ruta_db(self._ruta_archivo))):
            try:
                clientes.append(Cliente.from_dict(fila))
            except ValueError:
                continue
        return clientes

    def buscar(self, codigo: str) -> Cliente | None:
        buscado = str(codigo).strip()
        fila = nucleo.nativo.cliente_buscar(
            str(ruta_db(self._ruta_archivo)), buscado)
        if fila is None:
            return None
        try:
            return Cliente.from_dict(fila)
        except ValueError:
            return None

    def existe_nombre(self, nombre: str, excluir: str = "") -> bool:
        return bool(nucleo.nativo.cliente_existe_nombre(
            str(ruta_db(self._ruta_archivo)), nombre, excluir))

    def agregar(self, cliente: Cliente) -> Cliente:
        if cliente.codigo is not None:
            raise ValueError("El cliente ya tiene un código asignado.")
        identificador = nucleo.nativo.cliente_agregar(
            str(ruta_db(self._ruta_archivo)), datos_cliente(cliente))
        cliente.asignar_codigo(identificador)
        return cliente

    def actualizar(self, cliente: Cliente) -> None:
        if cliente.codigo is None:
            self.agregar(cliente)
            return
        nucleo.nativo.cliente_actualizar(
            str(ruta_db(self._ruta_archivo)),
            datos_cliente(cliente, incluir_codigo=True))

    def desactivar(self, codigo: str) -> bool:
        return bool(nucleo.nativo.cliente_desactivar(
            str(ruta_db(self._ruta_archivo)), str(codigo)))
