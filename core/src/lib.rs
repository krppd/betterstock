#![forbid(unsafe_code)]

use pyo3::prelude::*;

mod admin_db;
mod arqueo;
mod arqueo_db;
mod backup_db;
mod caja_db;
mod cantidades;
mod catalogo_db;
mod cierre_db;
mod codigo_db;
mod db;
mod decimal;
mod devoluciones;
mod dinero;
mod errores;
mod estadisticas;
mod estadisticas_db;
mod fecha;
mod identificador;
mod modelo;
mod prefs;
mod py_util;
mod recuento;
mod schema;
mod stock;
mod usuario_db;
mod venta_dominio;
mod venta_modelo;
mod ventas;
mod ventas_db;

#[pymodule]
fn bst_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("VERSION_API", 1)?;
    m.add_function(wrap_pyfunction!(
        identificador::identificador_normalizar_cuit,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(
        identificador::identificador_es_cuit_valido,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(identificador::identificador_tipo, m)?)?;
    m.add_function(wrap_pyfunction!(fecha::fecha_parsear, m)?)?;
    m.add_function(wrap_pyfunction!(fecha::fecha_rango_mes, m)?)?;
    m.add_function(wrap_pyfunction!(fecha::fecha_restar_dias, m)?)?;
    m.add_function(wrap_pyfunction!(fecha::fecha_periodo_anterior, m)?)?;
    m.add_function(wrap_pyfunction!(cantidades::redondear, m)?)?;
    m.add_function(wrap_pyfunction!(cantidades::redondear_texto_py, m)?)?;
    m.add_function(wrap_pyfunction!(cantidades::es_cantidad_py, m)?)?;
    m.add_function(wrap_pyfunction!(cantidades::stock_conteos_en_milesimas, m)?)?;
    m.add_function(wrap_pyfunction!(recuento::stock_conteos_normalizar, m)?)?;
    m.add_function(wrap_pyfunction!(recuento::stock_recuento_diferencia, m)?)?;
    m.add_function(wrap_pyfunction!(recuento::stock_recuento_preparar, m)?)?;
    m.add_function(wrap_pyfunction!(recuento::stock_recuento_aplicar, m)?)?;
    m.add_function(wrap_pyfunction!(arqueo::arqueo_calcular, m)?)?;
    m.add_function(wrap_pyfunction!(arqueo_db::arqueo_periodo, m)?)?;
    m.add_function(wrap_pyfunction!(arqueo_db::arqueo_devoluciones, m)?)?;
    m.add_function(wrap_pyfunction!(arqueo_db::arqueo_devoluciones_detalle, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::cierre_ya_cerrado, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::cierre_registrar, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::cierre_repo_listar, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::cierre_repo_del_dia, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::cierre_repo_agregar, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::turno_abrir, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::turno_abierto, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::turno_arqueo, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::turno_sugerir_fondo, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::turno_cerrar, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::turno_repo_listar, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::turno_repo_buscar, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::turno_repo_abierto, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::turno_repo_agregar, m)?)?;
    m.add_function(wrap_pyfunction!(cierre_db::turno_repo_actualizar, m)?)?;
    m.add_function(wrap_pyfunction!(caja_db::caja_registrar, m)?)?;
    m.add_function(wrap_pyfunction!(caja_db::caja_anular, m)?)?;
    m.add_function(wrap_pyfunction!(caja_db::caja_listar, m)?)?;
    m.add_function(wrap_pyfunction!(caja_db::caja_listar_intervalo, m)?)?;
    m.add_function(wrap_pyfunction!(caja_db::caja_obtener, m)?)?;
    m.add_function(wrap_pyfunction!(caja_db::caja_repo_agregar, m)?)?;
    m.add_function(wrap_pyfunction!(caja_db::caja_repo_actualizar, m)?)?;
    m.add_function(wrap_pyfunction!(codigo_db::codigo_validar, m)?)?;
    m.add_function(wrap_pyfunction!(codigo_db::codigo_buscar_activo, m)?)?;
    m.add_function(wrap_pyfunction!(codigo_db::codigo_listar, m)?)?;
    m.add_function(wrap_pyfunction!(codigo_db::codigo_generar, m)?)?;
    m.add_function(wrap_pyfunction!(codigo_db::codigo_revocar, m)?)?;
    m.add_function(wrap_pyfunction!(codigo_db::codigo_eliminar, m)?)?;
    m.add_function(wrap_pyfunction!(codigo_db::codigo_generar_numero, m)?)?;
    m.add_function(wrap_pyfunction!(codigo_db::codigo_generar_sal, m)?)?;
    m.add_function(wrap_pyfunction!(codigo_db::codigo_hashear, m)?)?;
    m.add_function(wrap_pyfunction!(codigo_db::codigo_verificar, m)?)?;
    m.add_function(wrap_pyfunction!(schema::db_inicializar, m)?)?;
    m.add_function(wrap_pyfunction!(schema::db_version_esquema, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::producto_listar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::producto_buscar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::producto_buscar_por_texto, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::productos_criticos, m)?)?;
    m.add_function(wrap_pyfunction!(
        catalogo_db::productos_stock_valorizado,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::producto_guardar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::producto_eliminar, m)?)?;
    m.add_function(wrap_pyfunction!(
        catalogo_db::producto_actualizar_precios,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::validar_producto, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::categoria_listar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::categoria_existe, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::categoria_agregar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::cliente_listar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::clientes_listar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::clientes_buscar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::cliente_buscar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::cliente_existe_nombre, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::cliente_agregar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::cliente_actualizar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::cliente_guardar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::cliente_desactivar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::comercio_guardar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::comercio_obtener, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::producto_validar_precio, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::producto_precio_vigente, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::producto_validar_cantidad, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::producto_validar_alicuota, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::producto_cantidad_fila, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::categoria_normalizar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::cliente_normalizar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::comercio_normalizar, m)?)?;
    m.add_function(wrap_pyfunction!(catalogo_db::producto_desde_fila, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_listar, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_buscar, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_agregar, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_guardar, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_crear, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_autenticar, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_cambiar_password, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_hashear_password, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_verificar_password, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_hash_viejo, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_normalizar, m)?)?;
    m.add_function(wrap_pyfunction!(usuario_db::usuario_normalizar_permiso, m)?)?;
    m.add_function(wrap_pyfunction!(admin_db::movimiento_listar, m)?)?;
    m.add_function(wrap_pyfunction!(admin_db::movimiento_agregar, m)?)?;
    m.add_function(wrap_pyfunction!(admin_db::movimiento_filtrar, m)?)?;
    m.add_function(wrap_pyfunction!(admin_db::movimiento_motivos, m)?)?;
    m.add_function(wrap_pyfunction!(admin_db::movimiento_hay_devoluciones, m)?)?;
    m.add_function(wrap_pyfunction!(backup_db::backup_generar, m)?)?;
    m.add_function(wrap_pyfunction!(backup_db::backup_validar, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_subtotal_py, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_iva_incluido_py, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_totales_py, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_validar_pagos_py, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_efectivo_py, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_candidatos_cantidad, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_validar_item, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_validar_descuento, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_validar_porcentaje, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_cantidad_item, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_cantidad_acumulada, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_cantidad_restante, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_tiene_separadores, m)?)?;
    m.add_function(wrap_pyfunction!(
        ventas::venta_validar_descripcion_comodin,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(
        ventas::venta_validar_texto_sin_separadores,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_validar_agregado, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_es_fiado, m)?)?;
    m.add_function(wrap_pyfunction!(ventas::venta_es_efectivo, m)?)?;
    m.add_function(wrap_pyfunction!(estadisticas::estadisticas_calcular, m)?)?;
    m.add_function(wrap_pyfunction!(estadisticas_db::estadisticas_informe, m)?)?;
    m.add_function(wrap_pyfunction!(
        estadisticas_db::estadisticas_primera_fecha,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(devoluciones::devolucion_registrar, m)?)?;
    m.add_function(wrap_pyfunction!(
        devoluciones::devolucion_registrar_con_codigo,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(
        devoluciones::devolucion_cantidades_devueltas,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(stock::stock_movimientos_aplicar, m)?)?;
    m.add_function(wrap_pyfunction!(stock::stock_movimiento_registrar, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::venta_cobrar, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::venta_medios_admitidos, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::venta_anular, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::venta_anular_con_codigo, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::venta_interpretar_codigo, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::venta_repo_listar, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::venta_repo_buscar, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::venta_repo_agregar, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::venta_repo_actualizar, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::venta_repo_marcar_anulada, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::anulacion_motivo_bloqueo, m)?)?;
    m.add_function(wrap_pyfunction!(ventas_db::anulacion_fuera_de_plazo, m)?)?;
    m.add_function(wrap_pyfunction!(
        ventas_db::venta_validar_motivo_anulacion,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(prefs::preferencias_parsear, m)?)?;
    m.add_function(wrap_pyfunction!(prefs::preferencias_serializar, m)?)?;
    m.add_function(wrap_pyfunction!(venta_modelo::venta_detalle_parsear, m)?)?;
    m.add_function(wrap_pyfunction!(venta_modelo::venta_detalle_serializar, m)?)?;
    m.add_function(wrap_pyfunction!(venta_modelo::venta_pagos_parsear, m)?)?;
    m.add_function(wrap_pyfunction!(venta_modelo::venta_pagos_serializar, m)?)?;
    m.add_function(wrap_pyfunction!(venta_modelo::venta_pago_normalizar, m)?)?;
    m.add_function(wrap_pyfunction!(venta_modelo::venta_pago_vuelto, m)?)?;
    m.add_function(wrap_pyfunction!(venta_modelo::venta_registrada_resumen, m)?)?;
    m.add_function(wrap_pyfunction!(venta_modelo::venta_pagos_resumen, m)?)?;
    m.add_function(wrap_pyfunction!(venta_modelo::venta_requiere_cuenta, m)?)?;
    m.add_function(wrap_pyfunction!(venta_modelo::venta_pago_unico, m)?)?;
    m.add_function(wrap_pyfunction!(modelo::caja_movimiento_normalizar, m)?)?;
    m.add_function(wrap_pyfunction!(modelo::movimiento_cantidad, m)?)?;
    m.add_function(wrap_pyfunction!(modelo::turno_normalizar, m)?)?;
    m.add_function(wrap_pyfunction!(modelo::turno_cierre_normalizar, m)?)?;
    m.add_function(wrap_pyfunction!(modelo::dinero_redondear, m)?)?;
    m.add_function(wrap_pyfunction!(modelo::cierre_cuadra, m)?)?;
    m.add_function(wrap_pyfunction!(modelo::movimiento_aplicar, m)?)?;
    m.add_function(wrap_pyfunction!(modelo::turno_intervalo, m)?)?;
    m.add_function(wrap_pyfunction!(modelo::turno_intervalo_contiene, m)?)?;
    Ok(())
}
