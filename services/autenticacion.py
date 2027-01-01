from __future__ import annotations

from models import usuario as usuario_modelo
from models.usuario import Usuario
from repositories.sqlite import ruta_db
from repositories.usuario_repositorio import UsuarioRepositorio
from utils import nucleo


class Autenticacion:
    LARGO_MINIMO_PASSWORD = 4

    def __init__(self, usuarios: UsuarioRepositorio) -> None:
        self._usuarios = usuarios
        self._usuario_actual: Usuario | None = None

    @property
    def usuario_actual(self) -> Usuario | None:
        return self._usuario_actual

    def inicializar(self, sembrar_iniciales: bool = True) -> None:
        self._usuarios.inicializar()

    def hay_usuarios(self) -> bool:
        return bool(nucleo.nativo.usuario_listar(
            str(ruta_db(self._usuarios.ruta_archivo))))

    def crear_usuario(self, nombre: str, password: str,
                      permiso: str = Usuario.PERMISO_ADMIN) -> Usuario:
        """Nuevo usuario; ValueError si el nombre ya existe."""
        datos = nucleo.nativo.usuario_crear(
            str(ruta_db(self._usuarios.ruta_archivo)),
            nombre, password, permiso, usuario_modelo.COSTOS_BCRYPT)
        usuario = Usuario.from_dict(datos)
        self._usuario_actual = usuario
        return usuario

    def iniciar_sesion(self, nombre: str, password: str) -> bool:
        datos = nucleo.nativo.usuario_autenticar(
            str(ruta_db(self._usuarios.ruta_archivo)),
            nombre, password, usuario_modelo.COSTOS_BCRYPT)
        if datos is None:
            return False
        self._usuario_actual = Usuario.from_dict(datos)
        return True

    def cerrar_sesion(self) -> None:
        self._usuario_actual = None

    def cambiar_password(self, password_actual: str,
                         password_nueva: str) -> None:
        usuario = self._usuario_actual
        if usuario is None:
            raise ValueError("No hay una sesión iniciada.")
        datos = nucleo.nativo.usuario_cambiar_password(
            str(ruta_db(self._usuarios.ruta_archivo)),
            usuario.nombre, password_actual, password_nueva,
            usuario_modelo.COSTOS_BCRYPT)
        self._usuario_actual = Usuario.from_dict(datos)
