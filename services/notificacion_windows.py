from __future__ import annotations

import base64
import os
import subprocess
import sys
import threading
import xml.sax.saxutils as sax
from pathlib import Path

APP_ID = "BetterStock.POS"
PROTOCOLO = "betterstock"
ACCION_URL = "bs://alertas"
_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_REGISTRO_OK = False
_REGISTRO_FALLIDO = False
_REGISTRO_EN_CURSO = False


def construir_xml(
    titulo: str,
    mensaje: str,
    accion_texto: str = "Ver alertas",
    accion_url: str = ACCION_URL,
    etiqueta: str = "stock",
) -> str:
    return (
        '<toast duration="long"><visual><binding template="ToastGeneric">'
        f"<text>{sax.escape(titulo)}</text><text>{sax.escape(mensaje)}</text>"
        "</binding></visual><actions>"
        f'<action content="{sax.escape(accion_texto, {chr(34): "&quot;"})}" '
        f'activationType="protocol" protocol="{sax.escape(accion_url, {chr(34): "&quot;"})}" />'
        '<action content="Descartar" activationType="system" arguments="dismiss" />'
        "</actions>"
        f"<tag>{sax.escape(etiqueta)}</tag></toast>"
    )


def _comando_exe() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    app = Path(__file__).resolve().parent.parent / "app.py"
    return f'"{sys.executable}" "{app}"'


def registrar_protocolo() -> None:
    if sys.platform != "win32":
        return
    import winreg

    base = winreg.HKEY_CURRENT_USER
    for subclave, valores in (
        (r"Software\Classes\bs", (("", "URL: BetterStock"), ("URL Protocol", ""))),
        (r"Software\Classes\bs\shell\open\command", (("", f'{_comando_exe()} "%1"'),)),
    ):
        clave = winreg.CreateKeyEx(base, subclave, 0, winreg.KEY_SET_VALUE)
        try:
            for nombre, valor in valores:
                winreg.SetValueEx(clave, nombre, 0, winreg.REG_SZ, valor)
        finally:
            winreg.CloseKey(clave)


def _ruta_shortcut() -> Path:
    return (
        Path(os.environ.get("APPDATA", ""))
        / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "BetterStock.lnk"
    )


def _ps_quote(texto: str) -> str:
    return "'" + texto.replace("'", "''") + "'"


def _registrar_app() -> None:
    exe = sys.executable if getattr(sys, "frozen", False) else sys.executable
    args = "" if getattr(sys, "frozen", False) else f' "{Path(__file__).resolve().parent.parent / "app.py"}"'
    destino = _ruta_shortcut()
    destino.parent.mkdir(parents=True, exist_ok=True)
    csharp = (
        "using System;\n"
        "using System.Runtime.InteropServices;\n"
        "[ComImport, Guid(\"000214F9-0000-0000-C000-000000000046\"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]\n"
        "interface IShellLinkW {}\n"
        "[ComImport, Guid(\"886D8EEB-8CF2-4446-8D02-CDB5192D6701\"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]\n"
        "interface IPropertyStore { int GetCount(out uint c); int GetAt(uint i, out PROPERTYKEY k); int GetValue(ref PROPERTYKEY k, out PropVariant v); int SetValue(ref PROPERTYKEY k, ref PropVariant v); int Commit(); }\n"
        "[ComImport, Guid(\"0000010B-0000-0000-C000-000000000046\"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]\n"
        "interface IPersistFile { int GetClassID(out Guid g); int IsDirty(); int Load(string f, uint m); int Save(string f, bool remember); int SaveCompleted(string f, int h); int GetCurFile(out string f); }\n"
        "[StructLayout(LayoutKind.Sequential, Pack = 4)] struct PROPERTYKEY { public Guid fmtid; public uint pid; }\n"
        "[StructLayout(LayoutKind.Sequential)] struct PropVariant { public ushort vt; public ushort w1; public ushort w2; public ushort w3; public IntPtr p; public int p2; }\n"
        "public class BetterStockAppId {\n"
        "  [DllImport(\"ole32.dll\")] static extern int PropVariantClear(ref PropVariant v);\n"
        "  public static void Set(string path, string appId) {\n"
        "    Type clsid = Type.GetTypeFromCLSID(new Guid(\"00021401-0000-0000-C000-000000000046\"));\n"
        "    object obj = Activator.CreateInstance(clsid);\n"
        "    try {\n"
        "      IShellLinkW enlace = (IShellLinkW)obj;\n"
        "      IPersistFile link = (IPersistFile)Marshal.GetComInterfaceForObject(enlace, typeof(IPersistFile));\n"
        "      int hr = link.Load(path, 0); if (hr != 0) Marshal.ThrowExceptionForHR(hr);\n"
        "      IPropertyStore store = (IPropertyStore)Marshal.GetComInterfaceForObject(enlace, typeof(IPropertyStore));\n"
        "      PROPERTYKEY key; key.fmtid = new Guid(\"9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3\"); key.pid = 4;\n"
        "      PropVariant pv; pv.vt = 31; pv.w1 = 0; pv.w2 = 0; pv.w3 = 0; pv.p = Marshal.StringToCoTaskMemUni(appId); pv.p2 = 0;\n"
        "      try { hr = store.SetValue(ref key, ref pv); if (hr != 0) Marshal.ThrowExceptionForHR(hr); hr = store.Commit(); if (hr != 0) Marshal.ThrowExceptionForHR(hr); }\n"
        "      finally { PropVariantClear(ref pv); }\n"
        "      hr = link.Save(path, true); if (hr != 0) Marshal.ThrowExceptionForHR(hr);\n"
        "    } finally { Marshal.ReleaseComObject(obj); }\n"
        "  }\n"
        "}"
    )
    script = (
        "$ErrorActionPreference = 'Stop'\n"
        "$ws = New-Object -ComObject WScript.Shell\n"
        f"$s = $ws.CreateShortcut({_ps_quote(str(destino))})\n"
        f"$s.TargetPath = {_ps_quote(exe)}\n"
        f"$s.Arguments = {_ps_quote(args.strip())}\n"
        f"$s.WorkingDirectory = {_ps_quote(str(Path(exe).parent))}\n"
        "$s.Save()\n"
        "Add-Type -TypeDefinition @'\n"
        + csharp + "\n'@\n"
        f"[BetterStockAppId]::Set({_ps_quote(str(destino))}, {_ps_quote(APP_ID)})\n"
    )
    codificado = base64.b64encode(script.encode("utf-16le")).decode()
    proceso = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", codificado],
        capture_output=True, text=True, timeout=60, check=False,
        creationflags=_SIN_VENTANA,
    )
    if proceso.returncode != 0 or not destino.exists():
        raise RuntimeError(
            f"registro de app fallo (rc={proceso.returncode}): "
            f"{(proceso.stderr or '')[-500:]}"
        )
    if _leer_app_id() != APP_ID:
        raise RuntimeError("AppUserModelId no quedo registrado en el acceso directo")


def _leer_app_id() -> str:
    carpeta = str(_ruta_shortcut().parent)
    script = (
        "$folder = (New-Object -ComObject Shell.Application).Namespace("
        + _ps_quote(carpeta)
        + ")\n"
        "$item = $folder.ParseName('BetterStock.lnk')\n"
        "if ($item) { $item.ExtendedProperty('System.AppUserModel.ID') }\n"
    )
    codificado = base64.b64encode(script.encode("utf-16le")).decode()
    proceso = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", codificado],
        capture_output=True, text=True, timeout=30, check=False,
        creationflags=_SIN_VENTANA,
    )
    return (proceso.stdout or "").strip()


def _registrar_en_segundo_plano() -> None:
    global _REGISTRO_OK, _REGISTRO_FALLIDO, _REGISTRO_EN_CURSO
    try:
        registrar_protocolo()
        if not _ruta_shortcut().exists() or _leer_app_id() != APP_ID:
            _registrar_app()
        _REGISTRO_OK = True
    except Exception:
        _REGISTRO_FALLIDO = True
    finally:
        _REGISTRO_EN_CURSO = False


def mostrar_toast(titulo: str, mensaje: str, accion_texto: str = "Ver alertas") -> None:
    if sys.platform != "win32":
        raise RuntimeError("las notificaciones nativas son solo de Windows")
    global _REGISTRO_EN_CURSO
    if _REGISTRO_FALLIDO:
        raise RuntimeError("registro de app ya fallo en esta sesion")
    if not _REGISTRO_OK:
        # Registrar por COM/PowerShell puede tardar segundos: nunca en el
        # hilo de la UI. El llamador cae a la bandeja esta vez y la
        # notificacion nativa llega a partir del registro completo.
        if not _REGISTRO_EN_CURSO:
            _REGISTRO_EN_CURSO = True
            threading.Thread(target=_registrar_en_segundo_plano, daemon=True).start()
        raise RuntimeError("registro de app en curso")
    xml = construir_xml(titulo, mensaje, accion_texto)
    script = (
        "$ErrorActionPreference = 'Stop'\n"
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null\n"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null\n"
        "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument\n"
        "$xml.LoadXml($env:BETTERSTOCK_TOAST_XML)\n"
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)\n"
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier({_ps_quote(APP_ID)}).Show($toast)\n"
    )
    codificado = base64.b64encode(script.encode("utf-16le")).decode()
    entorno = {**os.environ, "BETTERSTOCK_TOAST_XML": xml}
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
         "-EncodedCommand", codificado],
        env=entorno, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=_SIN_VENTANA,
    )
