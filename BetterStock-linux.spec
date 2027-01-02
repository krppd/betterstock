import sys
from importlib.util import find_spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).resolve()
sys.path.insert(0, str(root))

if find_spec("bst_core") is None or find_spec("bst_core.bst_core") is None:
    raise SystemExit("Missing native bst_core extension")

a = Analysis(
    [str(root / "app.py")],
    pathex=[str(root)],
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
