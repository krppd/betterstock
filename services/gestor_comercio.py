from __future__ import annotations

from models.comercio import Comercio
from utils import nucleo
from repositories.comercio_repositorio import ComercioRepositorio
from repositories.sqlite import ruta_db


class GestorComercio:
    def __init__(self, repositorio: ComercioRepositorio) -> None:
        self._repositorio = repositorio
        self._comercio: Comercio | None = None

    @property
    def comercio(self) -> Comercio | None:
        return self._comercio

    def inicializar(self) -> None:
        self._repositorio.inicializar()
        self._comercio = self._repositorio.obtener()

    def necesita_configuracion(self) -> bool:
        return self._comercio is None

    def configurar(
        self, nombre: str, direccion: str = "", cuit: str = "", telefono: str = ""
    ) -> Comercio:
        datos = nucleo.nativo.comercio_guardar(
            str(ruta_db(self._repositorio.ruta_archivo)),
            {
                "nombre": nombre,
                "direccion": direccion,
                "cuit": cuit,
                "telefono": telefono,
            })
        comercio = Comercio.from_dict(datos)
        self._comercio = comercio
        return comercio
