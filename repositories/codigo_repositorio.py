from __future__ import annotations

from datetime import date
from pathlib import Path

from config import DATA_DIR
from models.codigo_anulacion import CodigoAnulacion
from repositories.sqlite import ruta_db
from utils import nucleo


class CodigoRepositorio:
    def __init__(self, ruta_archivo: str | Path = DATA_DIR / "betterstock.db") -> None:
        self._ruta_archivo = Path(ruta_archivo)

    @property
    def ruta_archivo(self) -> Path:
        return self._ruta_archivo

    def inicializar(self) -> None:
        nucleo.nativo.db_inicializar(str(ruta_db(self._ruta_archivo)))

    @staticmethod
    def _modelo_nativo(datos: dict) -> CodigoAnulacion:
        return CodigoAnulacion(
            identificador=int(datos["identificador"]),
            etiqueta=str(datos["etiqueta"] or ""),
            hash_codigo=str(datos["hash_codigo"] or ""),
            salt=str(datos["salt"] or ""),
            creado=date.fromisoformat(str(datos["creado"])[:10]),
            activo=bool(datos["activo"]),
        )

    def generar(self, etiqueta: str = "") -> tuple[CodigoAnulacion, str]:
        datos, codigo = nucleo.nativo.codigo_generar(
            str(ruta_db(self._ruta_archivo)), etiqueta,
            date.today().isoformat())
        return self._modelo_nativo(datos), codigo

    def listar(self) -> list[CodigoAnulacion]:
        return [self._modelo_nativo(fila) for fila in
                nucleo.nativo.codigo_listar(str(ruta_db(self._ruta_archivo)))]

    def buscar_activo_por_codigo(self, codigo: str) -> CodigoAnulacion | None:
        limpio = (codigo or "").strip()
        if not limpio:
            return None
        datos = nucleo.nativo.codigo_buscar_activo(
            str(ruta_db(self._ruta_archivo)), limpio)
        return self._modelo_nativo(datos) if datos is not None else None

    def revocar(self, identificador: int) -> bool:
        return bool(nucleo.nativo.codigo_revocar(
            str(ruta_db(self._ruta_archivo)), int(identificador)))

    def eliminar(self, identificador: int) -> bool:
        return bool(nucleo.nativo.codigo_eliminar(
            str(ruta_db(self._ruta_archivo)), int(identificador)))
