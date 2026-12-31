# BetterStock — Architecture overview

BetterStock is a local-first desktop application. It has no always-on backend and
no telemetry: the user enters shop details and an administrator account, and every
record is stored on the user's computer.

## Components

- `core/` — independent public `bst_core` crate (Rust, PyO3, Maturin) with the
  shared numeric, accounting, statistics, stock batch and sales calculations.
  `utils/nucleo.py` uses it when available and falls back to the Python
  implementations in source runs; packaged binaries require the extension.
- `models/` — plain Python entities and validation (`Producto`, `Venta`, `Usuario`,
  CUIT/CUIL verification).
- `repositories/` — SQLite read/write layer. There is one repository per entity;
  no ORM is used.
- `services/` — business rules: inventory, sales, customers, backups, CSV
  import, report export, printing, and password hashing.
- `views/` — PyQt6 windows. Long operations are kept off the UI thread.
- `ui/` — Qt Designer files (`designer/`), generated classes (`generated/`), hand-written controls (`manual/`), own widgets (`widgets/`) and the statistics cards in QML (`qml/`). The colors and the typography come from `ui/tokens.json` and are exposed through `ui/tema.py`.
- `Recursos/` — images, fonts (Geist typeface under SIL Open Font License 1.1), and the compiled Qt resource file.

## Data storage

All runtime data lives in a SQLite database named `betterstock.db`, inside the
per-user data folder: `%APPDATA%\BetterStock` on Windows,
`$XDG_DATA_HOME/BetterStock` (or `~/.local/share/BetterStock`) elsewhere. The
`BETTERSTOCK_HOME` or `BETTERSTOCK_DATA_DIR` environment variables override
that folder, which is what the tests use. Exports and backups are written to an
`output/` folder next to the database. The folder is created automatically.

Backups are stored in `output/backups/`. Passwords are hashed with bcrypt and the
CUIT verification digit is checked offline, so the application does not need a
network connection to validate a tax identifier.

## Scope

This repository is the **base edition** and works without a license or a server.
It does not include electronic invoicing (ARCA), fiados/current accounts, or
optional premium features; those belong to BetterStock Mensual. Historical
fiado records remain stored and readable, while new debt operations are blocked
before any write. The repository has no plugin loader: the plan is always the
free one. The base edition has a single administrator account.

## Limits

The free edition has no plan-imposed cap on products, product imports, or the
statistics period.

## Development

Windows PowerShell:

```powershell
python -m pip install -r requirements-dev.txt
maturin build --release --locked --manifest-path core\Cargo.toml --interpreter python
$wheel = Get-ChildItem core\target\wheels\bst_core-*.whl | Select-Object -First 1
pip install --force-reinstall --no-deps $wheel.FullName
python -m pytest tests/ -q -p no:randomly
```

Without building `bst_core`, the source tree still runs and tests the Python
fallback implementations. Packaged builds (PyInstaller) fail fast if the
extension is missing.

Qt Designer files are layout references for the five existing Fluent screens.
Their corresponding classes in `ui/generated/` are maintained by hand.
See [Editing the UI](../README.md#editing-the-ui) for the per-file map and the
supported regeneration workflow for Qt-only screens.

## Portability

The application targets Windows (PowerShell) but the source is cross-platform and
is also exercised on Linux with `QT_QPA_PLATFORM=offscreen` in the test suite.
