from __future__ import annotations

import warnings
from datetime import datetime
from pathlib import Path

from config import DATA_DIR, OUTPUT_DIR
from repositories.sqlite import ruta_db
from utils import nucleo

PREFIJO = "betterstock_"
SUFIJO = ".db"
PATRON = f"{PREFIJO}*{SUFIJO}"
CANTIDAD_POR_DEFECTO = 15
NOMBRE_CARPETA = "backups"


class ErrorBackup(RuntimeError):
    pass


class ServicioBackup:

    def __init__(self, base: str | Path | None = None, directorio: str | Path | None = None) -> None:
        self._ruta_db = ruta_db(base if base is not None else DATA_DIR)
        self._directorio = Path(directorio) if directorio is not None else None
        self._mensajes: list[str] = []

    @property
    def ruta_db(self) -> Path:
        return self._ruta_db

    @property
    def mensajes(self) -> list[str]:
        return list(self._mensajes)

    def sacar_mensajes(self) -> list[str]:
        mensajes = list(dict.fromkeys(self._mensajes))
        self._mensajes.clear()
        return mensajes

    def directorio_backups(self) -> Path:
        return self._directorio if self._directorio is not None else OUTPUT_DIR / NOMBRE_CARPETA

    def generar(self) -> Path:
        if not self._ruta_db.is_file():
            raise ErrorBackup(f"No se encontró la base de datos en {self._ruta_db}.")
        try:
            self.directorio_backups().mkdir(parents=True, exist_ok=True)
            destino = self._reservar_copia()
        except OSError as error:
            raise ErrorBackup(f"No se pudo copiar la base de datos: {error}") from error
        try:
            nucleo.nativo.backup_generar(str(self._ruta_db), str(destino))
        except Exception as error:
            destino.unlink(missing_ok=True)
            raise ErrorBackup(f"No se pudo copiar la base de datos: {error}") from error
        self._avisar_copia(destino)
        return destino

    def rotar(self, cantidad: int = CANTIDAD_POR_DEFECTO) -> list[Path]:
        if cantidad < 0:
            raise ErrorBackup("La cantidad de copias a conservar no puede ser negativa.")
        self.directorio_backups().mkdir(parents=True, exist_ok=True)
        for viejo in self.listar()[cantidad:]:
            try:
                viejo.unlink()
            except OSError as error:
                warnings.warn(f"No se pudo borrar la copia {viejo.name}: {error}", RuntimeWarning, stacklevel=2)
        copias = self.listar()[:cantidad]
        if copias:
            self._avisar_copia(copias[0])
        return copias

    def listar(self) -> list[Path]:
        carpeta = self.directorio_backups()
        if not carpeta.is_dir():
            return []
        encontradas = [ruta for ruta in carpeta.glob(PATRON) if ruta.is_file()]
        return sorted(encontradas, key=lambda ruta: ruta.stat().st_mtime, reverse=True)

    def restaurar(self, origen: str | Path) -> None:
        origen = Path(origen)
        if not origen.is_file():
            raise ErrorBackup(f"No se encontró la copia {origen}.")
        if self._ruta_db.is_file() and origen.samefile(self._ruta_db):
            raise ErrorBackup("La copia y la base actual son el mismo archivo.")
        try:
            nucleo.nativo.backup_validar(str(origen))
        except Exception as error:
            if str(error) == "danada":
                raise ErrorBackup(
                    f"La copia {origen.name} está dañada y no se puede restaurar."
                ) from error
            raise ErrorBackup(
                f"La copia {origen.name} no es una base de datos válida: {error}"
            ) from error
        if self._ruta_db.is_file():
            try:
                self.generar()
            except ErrorBackup as error:
                raise ErrorBackup(
                    f"No se pudo respaldar la base actual, se aborta la restauración: {error}"
                ) from error
        try:
            self._ruta_db.parent.mkdir(parents=True, exist_ok=True)
            nucleo.nativo.backup_generar(str(origen), str(self._ruta_db))
        except Exception as error:
            raise ErrorBackup(f"No se pudo restaurar la copia: {error}") from error

    def total(self) -> int:
        return len(self.listar())

    def _avisar_copia(self, ruta: Path) -> None:
        return

    def _reservar_copia(self) -> Path:
        carpeta = self.directorio_backups()
        momento = datetime.now()
        base = f"{PREFIJO}{momento:%Y%m%d}"
        con_hora = f"{base}_{momento:%H%M%S}"
        nombre = base
        numero = 1
        while True:
            destino = carpeta / f"{nombre}{SUFIJO}"
            try:
                destino.touch(exist_ok=False)
                return destino
            except FileExistsError:
                nombre = con_hora if numero == 1 else f"{con_hora}_{numero}"
                numero += 1


def tamano_legible(ruta: Path) -> str:
    try:
        bytes_totales = max(ruta.stat().st_size, 0)
    except OSError:
        return "-"
    if bytes_totales < 1024:
        return f"{bytes_totales} B"
    if bytes_totales < 1024 * 1024:
        return f"{bytes_totales / 1024:.0f} KB"
    return f"{bytes_totales / (1024 * 1024):.1f} MB"
