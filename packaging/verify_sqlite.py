import os
import sys
from pathlib import Path

expected = Path(os.environ["BETTERSTOCK_SQLITE_LIB"]).resolve()
pid = sys.argv[1] if len(sys.argv) == 2 else "self"

if pid == "self":
    import sqlite3
    import bst_core

    assert sqlite3.sqlite_version_info >= (3, 45, 3)
    assert bst_core.db_version_esquema() > 0
    print(f"SQLite runtime version: {sqlite3.sqlite_version}")

loaded = set()
for line in Path(f"/proc/{pid}/maps").read_text().splitlines():
    fields = line.split(maxsplit=5)
    if len(fields) == 6 and "/libsqlite3.so" in fields[5]:
        loaded.add(Path(fields[5]).resolve())

assert loaded == {expected}, f"SQLite libraries loaded: {loaded}"
print("Rust and Python use one shared SQLite library")
