# BetterStock — External interface

This document describes the external interfaces of the free edition.

## Data location

- Database: `betterstock.db` inside the per-user data folder.
- Windows: `%APPDATA%\BetterStock`
- Linux/macOS: `$XDG_DATA_HOME/BetterStock` or `~/.local/share/BetterStock`
- Override: `BETTERSTOCK_HOME` or `BETTERSTOCK_DATA_DIR`
- Exports and backups: `output/` next to the database.

## Backup

- On-demand copy of the SQLite database, stored locally in `output/backups/`.

## Import

- CSV import of the product list (code, name, prices, stock, category, etc.).

## Interface scale

Touch mode enlarges text and selected control dimensions. It is not a uniform
zoom: icons, spacing, and window sizes still depend on each view. Changing the
preference takes effect the next time BetterStock starts. The operating
system's display scaling is separate.

The text-fitting check defaults to the standard layout. For focused checks,
run `python scripts/verificar_texto.py` with `--minimo`, `--tactil`,
`--dpi-125`, or `--datos-extremos`; flags can be combined. The 125% check
simulates Qt scaling, not an actual Windows session.

## Printing

- The sale dialog sends the ticket to the system printer. No PDF export, preview, or reprint is available.

## Network

- No outbound requests by default.
- Optional: Open Food Facts API for product photos (disabled by default).