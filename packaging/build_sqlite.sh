#!/usr/bin/env bash
set -euo pipefail
umask 022
cd "$(dirname "$0")/.."

out="$(realpath -m "$1")"
mkdir -p "$out/pkgconfig"
source_dir="$(cargo metadata --locked --format-version 1 --filter-platform x86_64-unknown-linux-gnu --manifest-path core/Cargo.toml |
    python -c 'import json, pathlib, sys; packages = json.load(sys.stdin)["packages"]; matches = [p for p in packages if p["name"] == "libsqlite3-sys"]; assert len(matches) == 1; print(pathlib.Path(matches[0]["manifest_path"]).parent / "sqlite3")')"
version="$(awk '$1=="#define" && $2=="SQLITE_VERSION" {gsub(/"/,"",$3); print $3; exit}' "$source_dir/sqlite3.h")"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
cc -O2 -fPIC -shared -Wl,-soname,libsqlite3.so.0 \
    -DSQLITE_THREADSAFE=1 -DSQLITE_ENABLE_COLUMN_METADATA \
    -DSQLITE_ENABLE_FTS3 -DSQLITE_ENABLE_FTS3_PARENTHESIS -DSQLITE_ENABLE_FTS5 \
    -DSQLITE_ENABLE_RTREE -DSQLITE_ENABLE_DBSTAT_VTAB -DSQLITE_ENABLE_MATH_FUNCTIONS \
    -DSQLITE_ENABLE_STAT4 -DSQLITE_ENABLE_LOAD_EXTENSION=1 -DSQLITE_USE_URI \
    "$source_dir/sqlite3.c" -o "$out/libsqlite3.so.0" -lm -ldl -pthread
ln -sf libsqlite3.so.0 "$out/libsqlite3.so"
install -m 0644 "$source_dir/sqlite3.h" "$out/sqlite3.h"
cat > "$out/pkgconfig/sqlite3.pc" <<PKG
prefix=$out
libdir=\${prefix}
includedir=\${prefix}

Name: SQLite
Description: Shared SQLite for BetterStock
Version: $version
Libs: -L\${libdir} -lsqlite3
Cflags: -I\${includedir}
PKG
printf 'SQLite %s built from Cargo.lock\n' "$version"
