use crate::db::error_sqlite;
use crate::errores::Error;
use pyo3::prelude::*;
use rusqlite::{Connection, OpenFlags, TransactionBehavior};
use std::fs;
use std::path::Path;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

const ESQUEMA: &str = "CREATE TABLE IF NOT EXISTS productos(codigo TEXT PRIMARY KEY, codigo_barras TEXT DEFAULT '', nombre TEXT NOT NULL, categoria TEXT DEFAULT '', unidad_medida TEXT DEFAULT '', precio_costo REAL DEFAULT 0, precio_venta REAL DEFAULT 0, stock_actual INTEGER DEFAULT 0, stock_minimo INTEGER DEFAULT 0, alicuota_iva REAL DEFAULT 21.0, precio_oferta REAL DEFAULT 0, promo_cantidad INTEGER DEFAULT 0, promo_precio REAL DEFAULT 0, fecha_vencimiento TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS movimientos(id_movimiento INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, codigo_producto TEXT NOT NULL, tipo TEXT NOT NULL, cantidad INTEGER NOT NULL, motivo TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS categorias(nombre TEXT PRIMARY KEY COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS usuarios(usuario TEXT PRIMARY KEY, password_hash TEXT NOT NULL, permiso TEXT DEFAULT 'vendedor', permisos_extra TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS comercio(nombre TEXT NOT NULL, direccion TEXT DEFAULT '', cuit TEXT DEFAULT '', telefono TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS clientes(codigo INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL UNIQUE COLLATE NOCASE, telefono TEXT DEFAULT '', limite REAL DEFAULT 0, activo INTEGER DEFAULT 1, doc_tipo INTEGER DEFAULT 99, doc_nro TEXT DEFAULT '', cond_iva INTEGER DEFAULT 5, email TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS cuenta_movimientos(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, cliente TEXT NOT NULL, tipo TEXT NOT NULL, importe REAL NOT NULL, detalle TEXT DEFAULT '', medio TEXT DEFAULT '', usuario TEXT DEFAULT '', hora TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS ventas(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, hora TEXT NOT NULL, total REAL DEFAULT 0, detalle TEXT DEFAULT '', descuento_global REAL DEFAULT 0, recargo REAL DEFAULT 0, monto_recibido REAL DEFAULT 0, vuelto REAL DEFAULT 0, estado TEXT DEFAULT 'activa', medio_pago TEXT DEFAULT '', datos_pago TEXT DEFAULT '', usuario TEXT DEFAULT '', cliente TEXT DEFAULT '', pagos TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS cierres(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, hora TEXT NOT NULL, cantidad_ventas INTEGER DEFAULT 0, total_esperado REAL DEFAULT 0, efectivo_esperado REAL DEFAULT 0, declarado REAL DEFAULT 0, diferencia REAL DEFAULT 0, sobrante REAL DEFAULT 0, faltante REAL DEFAULT 0, notas TEXT DEFAULT '', medios TEXT DEFAULT '', usuario TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS turnos(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha_apertura TEXT NOT NULL, hora_apertura TEXT NOT NULL, usuario_apertura TEXT DEFAULT '', fondo_inicial REAL DEFAULT 0, fecha_cierre TEXT DEFAULT '', hora_cierre TEXT DEFAULT '', usuario_cierre TEXT DEFAULT '', cantidad_ventas INTEGER DEFAULT 0, total_esperado REAL DEFAULT 0, efectivo_esperado REAL DEFAULT 0, declarado REAL DEFAULT 0, diferencia REAL DEFAULT 0, sobrante REAL DEFAULT 0, faltante REAL DEFAULT 0, medios TEXT DEFAULT '', notas TEXT DEFAULT '', estado TEXT DEFAULT 'abierto');
CREATE TABLE IF NOT EXISTS importaciones(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, archivo TEXT NOT NULL, creados INTEGER DEFAULT 0, actualizados INTEGER DEFAULT 0, omitidos INTEGER DEFAULT 0, errores INTEGER DEFAULT 0, backup TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS codigos_anulacion(id INTEGER PRIMARY KEY AUTOINCREMENT, etiqueta TEXT DEFAULT '', hash_codigo TEXT NOT NULL, salt TEXT NOT NULL, creado TEXT NOT NULL, activo INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS proveedores(id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL UNIQUE COLLATE NOCASE, cuit TEXT DEFAULT '', telefono TEXT DEFAULT '', email TEXT DEFAULT '', notas TEXT DEFAULT '', activo INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS compras(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, proveedor_id INTEGER NOT NULL, tipo_comprobante TEXT DEFAULT 'remito', numero_comprobante TEXT DEFAULT '', ajuste REAL DEFAULT 0, total REAL DEFAULT 0, usuario TEXT DEFAULT '', anulada INTEGER DEFAULT 0, anulada_por TEXT DEFAULT '', motivo_anulacion TEXT DEFAULT '', notas TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS compra_items(id INTEGER PRIMARY KEY AUTOINCREMENT, compra_id INTEGER NOT NULL, codigo_producto TEXT NOT NULL, cantidad REAL NOT NULL, costo_unitario REAL NOT NULL, alicuota_iva REAL DEFAULT 21, costo_anterior REAL DEFAULT 0, subtotal REAL NOT NULL);
CREATE TABLE IF NOT EXISTS caja_movimientos(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, hora TEXT NOT NULL, tipo TEXT NOT NULL, concepto TEXT NOT NULL, categoria TEXT DEFAULT '', importe REAL NOT NULL, usuario TEXT DEFAULT '', anulado INTEGER DEFAULT 0, anulado_por TEXT DEFAULT '', motivo_anulacion TEXT DEFAULT '');
CREATE TRIGGER IF NOT EXISTS impedir_borrado_caja_movimientos BEFORE DELETE ON caja_movimientos BEGIN SELECT RAISE(ABORT, 'No se pueden borrar movimientos de caja'); END;
CREATE TABLE IF NOT EXISTS devoluciones(id INTEGER PRIMARY KEY AUTOINCREMENT, venta_id INTEGER NOT NULL, fecha TEXT NOT NULL, hora TEXT NOT NULL, usuario TEXT DEFAULT '', total REAL DEFAULT 0, anulada INTEGER DEFAULT 0, motivo TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS devolucion_items(id INTEGER PRIMARY KEY AUTOINCREMENT, devolucion_id INTEGER NOT NULL, codigo_producto TEXT NOT NULL, cantidad REAL NOT NULL, precio_unitario REAL NOT NULL, subtotal REAL NOT NULL);
CREATE TABLE IF NOT EXISTS presupuestos(id INTEGER PRIMARY KEY AUTOINCREMENT, numero INTEGER, fecha TEXT NOT NULL, hora TEXT NOT NULL, cliente_codigo TEXT DEFAULT '', total REAL DEFAULT 0, detalle TEXT DEFAULT '', estado TEXT DEFAULT 'pendiente', notas TEXT DEFAULT '', validez_dias INTEGER DEFAULT 2);
CREATE TABLE IF NOT EXISTS facturacion_config(
    id INTEGER PRIMARY KEY CHECK (id = 1),
    cuit TEXT NOT NULL DEFAULT '',
    pto_vta INTEGER NOT NULL DEFAULT 1,
    modo TEXT NOT NULL DEFAULT 'homologacion',
    condicion_iva TEXT NOT NULL DEFAULT 'monotributo',
    habilitado INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS comprobantes(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    id_venta INTEGER,
    tipo_cbte INTEGER NOT NULL,
    pto_vta INTEGER NOT NULL,
    nro_cbte INTEGER NOT NULL,
    fecha_emision TEXT NOT NULL,
    cuit_emisor TEXT NOT NULL,
    doc_tipo INTEGER NOT NULL,
    doc_nro TEXT NOT NULL,
    total REAL NOT NULL,
    neto REAL NOT NULL,
    iva REAL DEFAULT 0.0,
    condicion_iva_receptor INTEGER DEFAULT 5,
    cae TEXT DEFAULT '',
    vto_cae TEXT DEFAULT '',
    resultado TEXT DEFAULT '',
    estado TEXT NOT NULL DEFAULT 'pendiente',
    observaciones TEXT DEFAULT '',
    error_mensaje TEXT DEFAULT '',
    receptor_nombre TEXT DEFAULT '',
    id_cbte_asociado INTEGER,
    creado_en TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS facturacion_cola(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    id_venta INTEGER NOT NULL UNIQUE,
    cliente_codigo TEXT DEFAULT '',
    estado TEXT NOT NULL DEFAULT 'pendiente',
    intentos INTEGER NOT NULL DEFAULT 0,
    proximo_intento TEXT DEFAULT '',
    ultimo_error TEXT DEFAULT '',
    creado_en TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);";

const INDICES: &str = "CREATE INDEX IF NOT EXISTS idx_movimientos_fecha ON movimientos(fecha);
CREATE INDEX IF NOT EXISTS idx_movimientos_producto ON movimientos(codigo_producto);
CREATE INDEX IF NOT EXISTS idx_ventas_fecha ON ventas(fecha);
CREATE INDEX IF NOT EXISTS idx_cuenta_cliente ON cuenta_movimientos(cliente);
CREATE INDEX IF NOT EXISTS idx_cuenta_fecha ON cuenta_movimientos(fecha);
CREATE INDEX IF NOT EXISTS idx_compras_fecha ON compras(fecha);
CREATE INDEX IF NOT EXISTS idx_compra_items_compra ON compra_items(compra_id);
CREATE INDEX IF NOT EXISTS idx_devoluciones_venta ON devoluciones(venta_id);
CREATE INDEX IF NOT EXISTS idx_devoluciones_fecha ON devoluciones(fecha);
CREATE INDEX IF NOT EXISTS idx_devolucion_items_devolucion ON devolucion_items(devolucion_id);
CREATE INDEX IF NOT EXISTS idx_caja_fecha ON caja_movimientos(fecha);
CREATE INDEX IF NOT EXISTS idx_productos_barras ON productos(codigo_barras);
CREATE INDEX IF NOT EXISTS idx_comprobantes_venta ON comprobantes(id_venta);
CREATE INDEX IF NOT EXISTS idx_comprobantes_numero ON comprobantes(pto_vta, tipo_cbte, nro_cbte);
CREATE INDEX IF NOT EXISTS idx_facturacion_cola_estado ON facturacion_cola(estado);";

const VERSION_ESQUEMA: i64 = 1;

const ESQUEMA_LOTES: [&str; 6] = [
    "CREATE TABLE lote_productos(
        identidad TEXT PRIMARY KEY NOT NULL,
        codigo_origen TEXT NOT NULL,
        stock_control_milesimas INTEGER NOT NULL CHECK(
            typeof(stock_control_milesimas)='integer' AND stock_control_milesimas BETWEEN 0 AND 999999999),
        movimiento_control INTEGER NOT NULL DEFAULT 0
    )",
    "ALTER TABLE productos ADD COLUMN identidad_lotes TEXT REFERENCES lote_productos(identidad)",
    "CREATE UNIQUE INDEX idx_productos_identidad_lotes
       ON productos(identidad_lotes) WHERE identidad_lotes IS NOT NULL",
    "CREATE TABLE producto_lotes(
        id INTEGER PRIMARY KEY,
        identidad_producto TEXT NOT NULL REFERENCES lote_productos(identidad),
        numero_lote TEXT NOT NULL CHECK(length(trim(numero_lote)) BETWEEN 1 AND 80),
        fecha_vencimiento TEXT CHECK(fecha_vencimiento IS NULL OR
          (length(fecha_vencimiento)=10 AND fecha_vencimiento GLOB
          '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]')),
        saldo_milesimas INTEGER NOT NULL DEFAULT 0 CHECK(
            typeof(saldo_milesimas)='integer' AND saldo_milesimas BETWEEN 0 AND 999999999),
        UNIQUE(identidad_producto,numero_lote)
    )",
    "CREATE INDEX idx_producto_lotes_vencimiento ON producto_lotes(fecha_vencimiento)
       WHERE fecha_vencimiento IS NOT NULL",
    "CREATE TABLE lote_movimientos(
        id INTEGER PRIMARY KEY,
        lote_id INTEGER NOT NULL REFERENCES producto_lotes(id),
        id_movimiento INTEGER REFERENCES movimientos(id_movimiento),
        tipo TEXT NOT NULL,
        cantidad_milesimas INTEGER NOT NULL CHECK(
           typeof(cantidad_milesimas)='integer' AND cantidad_milesimas<>0),
        fecha TEXT NOT NULL,
        usuario TEXT NOT NULL
    )",
];
const INDICE_LOTES: &str = "CREATE INDEX idx_lote_movimientos_lote ON lote_movimientos(lote_id,id)";

fn existe(conexion: &Connection, tipo: &str, nombre: &str) -> Result<bool, Error> {
    let mut sentencia = conexion
        .prepare("SELECT 1 FROM sqlite_schema WHERE type=? AND name=?")
        .map_err(error_sqlite)?;
    let existe = sentencia
        .exists(rusqlite::params![tipo, nombre])
        .map_err(error_sqlite)?;
    Ok(existe)
}

fn resguardar(ruta: &Path) -> Result<(), Error> {
    let conexion = Connection::open_with_flags(ruta, OpenFlags::SQLITE_OPEN_READ_ONLY)
        .map_err(error_sqlite)?;
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|error| Error::Negocio(error.to_string()))?
        .as_nanos();
    let nombre = ruta
        .file_name()
        .map(|nombre| nombre.to_string_lossy().to_string())
        .unwrap_or_else(|| "betterstock.db".to_string());
    let destino = ruta
        .parent()
        .unwrap_or_else(|| Path::new("."))
        .join(format!(
            "{nombre}.pre-lotes-{}_{nanos}.bak",
            std::process::id()
        ));
    let resultado = (|| -> Result<(), Error> {
        conexion
            .backup(
                rusqlite::MAIN_DB,
                &destino,
                None::<fn(rusqlite::backup::Progress)>,
            )
            .map_err(error_sqlite)?;
        let copia = Connection::open(&destino).map_err(error_sqlite)?;
        let chequeo: String = copia
            .query_row("PRAGMA quick_check", [], |fila| fila.get(0))
            .map_err(error_sqlite)?;
        if chequeo != "ok" {
            return Err(Error::Negocio(
                "No se pudo verificar el respaldo previo a lotes.".to_string(),
            ));
        }
        Ok(())
    })();
    if resultado.is_err() {
        let _ = fs::remove_file(&destino);
    }
    resultado
}

fn preparar_lotes(conexion: &Connection, ruta: &Path, respaldar: bool) -> Result<(), Error> {
    if existe(conexion, "index", "idx_lote_movimientos_lote")? {
        return Ok(());
    }
    if respaldar {
        resguardar(ruta)?;
    }
    for sentencia in ESQUEMA_LOTES {
        conexion.execute(sentencia, []).map_err(error_sqlite)?;
    }
    conexion.execute(INDICE_LOTES, []).map_err(error_sqlite)?;
    Ok(())
}

fn columnas(conexion: &Connection, tabla: &str) -> Result<Vec<String>, Error> {
    let mut sentencia = conexion
        .prepare(&format!("PRAGMA table_info({tabla})"))
        .map_err(error_sqlite)?;
    let filas = sentencia
        .query_map([], |fila| fila.get::<_, String>(1))
        .map_err(error_sqlite)?;
    let mut salida = Vec::new();
    for fila in filas {
        salida.push(fila.map_err(error_sqlite)?);
    }
    Ok(salida)
}

fn migrar_usuarios(conexion: &Connection) -> Result<(), Error> {
    let columnas = columnas(conexion, "usuarios")?;
    if !columnas.iter().any(|columna| columna == "permiso") {
        conexion
            .execute(
                "ALTER TABLE usuarios ADD COLUMN permiso TEXT DEFAULT 'vendedor'",
                [],
            )
            .map_err(error_sqlite)?;
        conexion
            .execute(
                "UPDATE usuarios SET permiso = 'administrador' WHERE usuario = 'admin'",
                [],
            )
            .map_err(error_sqlite)?;
    }
    if !columnas.iter().any(|columna| columna == "permisos_extra") {
        conexion
            .execute(
                "ALTER TABLE usuarios ADD COLUMN permisos_extra TEXT DEFAULT ''",
                [],
            )
            .map_err(error_sqlite)?;
    }
    Ok(())
}

fn migrar_cierres(conexion: &Connection) -> Result<(), Error> {
    let columnas = columnas(conexion, "cierres")?;
    if !columnas.iter().any(|columna| columna == "usuario") {
        conexion
            .execute("ALTER TABLE cierres ADD COLUMN usuario TEXT DEFAULT ''", [])
            .map_err(error_sqlite)?;
    }
    Ok(())
}

fn migrar_productos(conexion: &Connection) -> Result<(), Error> {
    let columnas = columnas(conexion, "productos")?;
    for (columna, definicion) in [
        ("codigo_barras", "TEXT DEFAULT ''"),
        ("fecha_vencimiento", "TEXT DEFAULT ''"),
        ("promo_cantidad", "INTEGER DEFAULT 0"),
        ("promo_precio", "REAL DEFAULT 0"),
    ] {
        if !columnas.iter().any(|existente| existente == columna) {
            conexion
                .execute(
                    &format!("ALTER TABLE productos ADD COLUMN {columna} {definicion}"),
                    [],
                )
                .map_err(error_sqlite)?;
        }
    }
    Ok(())
}

fn migrar_ventas(conexion: &Connection) -> Result<(), Error> {
    let columnas = columnas(conexion, "ventas")?;
    if !columnas.iter().any(|columna| columna == "pagos") {
        conexion
            .execute("ALTER TABLE ventas ADD COLUMN pagos TEXT DEFAULT ''", [])
            .map_err(error_sqlite)?;
    }
    Ok(())
}

fn migrar_cuenta(conexion: &Connection) -> Result<(), Error> {
    let columnas = columnas(conexion, "cuenta_movimientos")?;
    if !columnas.iter().any(|columna| columna == "hora") {
        conexion
            .execute(
                "ALTER TABLE cuenta_movimientos ADD COLUMN hora TEXT DEFAULT ''",
                [],
            )
            .map_err(error_sqlite)?;
    }
    Ok(())
}

fn migrar_clientes(conexion: &Connection) -> Result<(), Error> {
    let columnas = columnas(conexion, "clientes")?;
    for (columna, definicion) in [
        ("doc_tipo", "INTEGER DEFAULT 99"),
        ("doc_nro", "TEXT DEFAULT ''"),
        ("cond_iva", "INTEGER DEFAULT 5"),
        ("email", "TEXT DEFAULT ''"),
    ] {
        if !columnas.iter().any(|existente| existente == columna) {
            conexion
                .execute(
                    &format!("ALTER TABLE clientes ADD COLUMN {columna} {definicion}"),
                    [],
                )
                .map_err(error_sqlite)?;
        }
    }
    Ok(())
}

fn inicializar_conexion(conexion: &mut Connection, ruta: &Path) -> Result<(), Error> {
    let tx = conexion
        .transaction_with_behavior(TransactionBehavior::Immediate)
        .map_err(error_sqlite)?;
    migrar(&tx, ruta)?;
    tx.commit().map_err(error_sqlite)
}

fn migrar(conexion: &Connection, ruta: &Path) -> Result<(), Error> {
    let version: i64 = conexion
        .query_row("PRAGMA user_version", [], |fila| fila.get(0))
        .map_err(error_sqlite)?;
    let existente = existe(conexion, "table", "productos")?;
    let inicializar = version < VERSION_ESQUEMA;
    if existente {
        preparar_lotes(conexion, ruta, true)?;
    }
    if inicializar {
        conexion.execute_batch(ESQUEMA).map_err(error_sqlite)?;
    }
    migrar_usuarios(conexion)?;
    migrar_cierres(conexion)?;
    migrar_productos(conexion)?;
    migrar_ventas(conexion)?;
    migrar_clientes(conexion)?;
    migrar_cuenta(conexion)?;
    if inicializar {
        conexion.execute_batch(INDICES).map_err(error_sqlite)?;
        conexion
            .execute(&format!("PRAGMA user_version = {VERSION_ESQUEMA}"), [])
            .map_err(error_sqlite)?;
    }
    if !existente {
        preparar_lotes(conexion, ruta, false)?;
    }
    Ok(())
}

pub fn inicializar(ruta: &str) -> Result<(), Error> {
    let camino = Path::new(ruta);
    if let Some(padre) = camino.parent()
        && !padre.as_os_str().is_empty()
    {
        fs::create_dir_all(padre).map_err(|error| Error::Negocio(error.to_string()))?;
    }
    let mut conexion = Connection::open(camino).map_err(error_sqlite)?;
    conexion
        .busy_timeout(Duration::from_millis(5000))
        .map_err(error_sqlite)?;
    conexion
        .pragma_update(None, "journal_mode", "WAL")
        .map_err(error_sqlite)?;
    conexion
        .pragma_update(None, "foreign_keys", "ON")
        .map_err(error_sqlite)?;
    inicializar_conexion(&mut conexion, camino)
}

pub fn faltan_columnas_migradas(conexion: &Connection) -> bool {
    conexion.prepare("SELECT productos.codigo_barras, productos.fecha_vencimiento, productos.promo_cantidad, productos.promo_precio, usuarios.permiso, usuarios.permisos_extra, cierres.usuario, ventas.pagos, cuenta_movimientos.hora, clientes.doc_tipo, clientes.doc_nro, clientes.cond_iva, clientes.email FROM productos, usuarios, cierres, ventas, cuenta_movimientos, clientes LIMIT 0").is_err()
}

pub fn asegurar_version(conexion: &mut Connection, ruta: &str) -> Result<(), Error> {
    let version: i64 = conexion
        .query_row("PRAGMA user_version", [], |fila| fila.get(0))
        .map_err(error_sqlite)?;
    if version < VERSION_ESQUEMA
        || !existe(conexion, "index", "idx_lote_movimientos_lote")?
        || faltan_columnas_migradas(conexion)
    {
        inicializar_conexion(conexion, Path::new(ruta))?;
    }
    Ok(())
}

#[pyfunction]
pub fn db_inicializar(py: Python<'_>, ruta: &str) -> PyResult<()> {
    inicializar(ruta).map_err(|error| error.a_pyerr(py))
}

#[pyfunction]
pub fn db_version_esquema() -> i64 {
    VERSION_ESQUEMA
}
