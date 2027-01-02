import os
import sys
from importlib.util import find_spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).resolve()
sys.path.insert(0, str(root))

if find_spec("bst_core") is None or find_spec("bst_core.bst_core") is None:
    raise SystemExit("Missing native bst_core extension")

sqlite_lib = Path(os.environ["BETTERSTOCK_SQLITE_LIB"]).resolve()
if sqlite_lib.name != "libsqlite3.so.0" or not sqlite_lib.is_file():
    raise SystemExit("Missing shared SQLite library")

a = Analysis(
    [str(root / "app.py")],
    pathex=[str(root)],
    binaries=[(str(sqlite_lib), ".")],
    datas=[
        (str(root / "Recursos"), "Recursos"),
        (str(root / "ui"), "ui"),
        (str(root / "config.py"), "."),
    ] + collect_data_files("qfluentwidgets"),
    hiddenimports=[
        "bcrypt",
        "bst_core",
        "bst_core.bst_core",
        "PyQt6.QtSvg",
        "PyQt6.QtPrintSupport",
        "sqlite3",
    ] + collect_submodules("qfluentwidgets"),
    excludes=["tests", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="BetterStock",
          debug=False, strip=False, upx=False, console=True)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="BetterStock")
