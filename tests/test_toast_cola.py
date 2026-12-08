from __future__ import annotations

from ui.widgets.toast.cola import (
    DEFAULT_SETTINGS,
    POSICIONES,
    TOAST_POSITIONS,
    VARIANT_ICON,
    ColaAvisos,
    Fila,
    normalizar_tipo,
)

def test_ocho_posiciones_y_defaults() -> None:
    assert len(TOAST_POSITIONS) == 8
    assert POSICIONES == TOAST_POSITIONS
    assert "center-left" in TOAST_POSITIONS
    assert "center-right" in TOAST_POSITIONS
    assert DEFAULT_SETTINGS == {"position": "top-center", "duration": 4000, "max": 5}

def test_variant_icon_y_resolucion_icon() -> None:
    assert VARIANT_ICON == {
        "success": "check_circle",
        "error": "error",
        "warning": "warning",
        "info": "info",
        "neutral": None,
    }
    cola = ColaAvisos()
    id_ok = cola.show({"message": "Listo", "variant": "success"})
    id_sin = cola.show({"message": "Sin icono", "variant": "success", "icon": None})
    id_emoji = cola.show({"message": "Fiesta", "variant": "neutral", "icon": "🎉"})
    assert cola.get(id_ok).icono == "check_circle"
    assert cola.get(id_sin).icono is None
    assert cola.get(id_emoji).icono == "🎉"

def test_key_dedupea_y_suma_reinicios() -> None:
    cola = ColaAvisos()
    primero = cola.mostrar({"mensaje": "uno", "key": "stock", "tipo": "info"})
    segundo = cola.mostrar({"mensaje": "dos", "key": "stock", "tipo": "warning"})

    assert primero == segundo
    assert len(cola.getItems()) == 1
    item = cola.getItems()[0]
    assert item.mensaje == "dos"
    assert item.tipo == "warning"
    assert item.icono == "warning"
    assert item.reinicios == 1
    assert item.closing is False

def test_key_no_dedupea_un_aviso_saliendo() -> None:
    cola = ColaAvisos()
    primero = cola.mostrar({"mensaje": "uno", "key": "x"})
    cola.descartar(primero)
    segundo = cola.mostrar({"mensaje": "dos", "key": "x"})
    assert segundo != primero
    assert len([i for i in cola.items if not i.closing]) == 1

def test_enforce_limit_y_max_cero() -> None:
    cola = ColaAvisos({"max": 2})
    primero = cola.mostrar({"mensaje": "1", "posicion": "center-left"})
    cola.mostrar({"mensaje": "2", "posicion": "center-left"})
    cola.mostrar({"mensaje": "3", "posicion": "center-left"})
    cola.mostrar({"mensaje": "otro", "posicion": "center-right"})

    assert cola.obtener(primero).closing is True
    assert len([i for i in cola.items if i.posicion == "center-left" and not i.closing]) == 2
    assert len([i for i in cola.items if i.posicion == "center-right" and not i.closing]) == 1

    cola_libre = ColaAvisos({"max": 0})
    for n in range(10):
        cola_libre.mostrar({"mensaje": str(n)})
    assert len([i for i in cola_libre.items if not i.closing]) == 10

def test_descartar_quitar_descartar_todos_y_configure() -> None:
    cola = ColaAvisos()
    cola.configure({"position": "bottom-center", "duration": 0})
    assert cola.getSettings()["position"] == "bottom-center"

    uno = cola.show({"message": "uno"})
    dos = cola.show({"message": "dos"})
    assert cola.get(uno).closable is True
    # Sin posición explícita, los avisos que no son success van a la derecha;
    # la posición configurada es el ancla de las confirmaciones.
    assert cola.get(uno).posicion == "top-right"

    cola.dismiss(uno)
    assert cola.get(uno).closing is True
    assert cola.remove(uno) is True
    assert cola.get(uno) is None
    assert cola.remove(uno) is False

    cola.dismissAll()
    assert cola.get(dos).closing is True

def test_posicion_por_tipo_y_explicita_gana() -> None:
    cola = ColaAvisos()
    ok = cola.mostrar({"mensaje": "guardado", "tipo": "success"})
    warn = cola.mostrar({"mensaje": "ojo", "tipo": "warning"})
    err = cola.mostrar({"mensaje": "falló", "tipo": "error"})
    manual = cola.mostrar(
        {"mensaje": "manual", "tipo": "success", "posicion": "bottom-left"})

    assert cola.obtener(ok).posicion == "top-center"
    assert cola.obtener(warn).posicion == "top-right"
    assert cola.obtener(err).posicion == "top-right"
    assert cola.obtener(manual).posicion == "bottom-left"

def test_suscribir_notifica_inmutable_y_desuscribir() -> None:
    cola = ColaAvisos()
    registros: list[list] = []
    desuscribir = cola.subscribe(registros.append)
    cola.show({"message": "hola"})
    assert len(registros) == 1
    assert registros[0][0].mensaje == "hola"
    desuscribir()
    cola.show({"message": "chau"})
    assert len(registros) == 1

def test_alias_y_fila() -> None:
    assert normalizar_tipo("aviso") == "info"
    assert normalizar_tipo("limite") == "warning"
    assert normalizar_tipo("vencimiento") == "warning"
    assert normalizar_tipo("critico") == "error"
    assert normalizar_tipo("desconocido") == "info"
    fila = Fila("Yerba", "stock 0", critico=True)
    assert (fila.nombre, fila.badge, fila.critico) == ("Yerba", "stock 0", True)
