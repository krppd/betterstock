# Free edition

This repository is the free edition of BetterStock. It runs entirely on the
user's computer: no server, license or activation is required.

## What it includes

- Full point of sale: products, sales and cash register, split payments, customers,
  movements, stock counts, statistics, CSV import, ticket printing, local backup
  and cash shifts.
- Customer profiles keep their fiscal data, but fiados and current accounts belong
  to BetterStock Mensual. Historical fiado records stay readable and are blocked
  before any write; no new debt sales or account payments are offered here.
- The shared Rust/PyO3 core (`bst_core`) accelerates calculations and transactions;
  source runs can fall back to Python, while packaged binaries require it.
- A single administrator user, created on the first run, who can change their own
  password.
- Movement filtering by reason, including the history of each stock count.
- General settings, backups and cancellation codes.

## What it does not include

- Fiados and current accounts: they moved to BetterStock Mensual. Historical
  records remain stored and readable, but writes that alter their debt are
  blocked before touching the database.
- Electronic invoicing (ARCA): there is no assistant, issuing, CAE or fiscal QR.
- Expiration alerts: the code is in the application, but the table that lists the
  expired products stays hidden in this edition.
- Exporting the reports to CSV or PDF: the buttons stay hidden in this edition.
- Optional premium features. They are not part of this repository, and this
  repository has no plugin loader: the plan is always the free one.

## What this edition does not limit

There are no hard limits on this edition. The product list is not capped, the
CSV import is not capped, and the statistics cover every month the database
holds.

The plan values in `services/planes.py` are the ones the paid edition checks
against. In this edition they only shape what the interface offers:

- The statistics period offers the last 12 months, which is what this edition
  shows (`views/ventana_estadisticas.py`).
- The product counter is only a notice: when it is reached the app offers to
  continue anyway (`views/ventana_productos.py`).

Nothing here is a restriction you can run into: this program is MIT licensed,
so its source is public and every one of these checks can be read and changed
by whoever runs it.

## Tests

```bash
python3 -m pytest tests/ -q -p no:randomly
```

## Native Windows rendering

The window uses the native Windows stack instead of the cross-platform one:

- Fonts are rendered by DirectWrite, the engine native Windows apps use.
- Widgets that Fluent does not paint itself (combo boxes, spin boxes, menus,
  message boxes) follow the `windowsvista` style. Outside Windows the app keeps
  the `Fusion` style.
- The Mica backdrop is left to the Fluent library. The app only applies the
  native rounded corners, so it does not overwrite the library's frame margins.
- The navigation sidebar can use the acrylic effect.

Two dependencies are required for the acrylic blur: `scipy` and `colorthief`.
They come with the `PyQt6-Fluent-Widgets[full]` extra, pinned to `scipy<2`
because SciPy 2.0 removes `scipy.ndimage.filters`, the module the blur imports.
Run `pip install -r requirements.txt` after pulling.

`ui/compat_fluent.py` patches a bug in qfluentwidgets 1.11.3, where the calendar
scroll view disconnects its animation with a wildcard call and makes Qt print
`wildcard call disconnects from destroyed signal`. `aplicar_parches()` must run
once at startup, before any window is created.

The visual result still has to be confirmed on Windows 10/11: the Mica backdrop
needs Windows 11 22H2 or newer, and `output/fuentes.log` reports whether a font
had to be loaded from memory because DirectWrite could not read it from disk.

