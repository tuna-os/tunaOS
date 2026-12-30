---
symptom: "The guppy Pantheon overlay probe stops in `meson` with ``Package `ibus-1.0' not found in specified Vala API directories or GObject-Introspection GIR directories`` (run 51635578770, [#5436](https://github.com/tuna-os/tunaOS/issues/5436))"
area: "desktop"
legacy_row: 265
---

# The guppy Pantheon overlay probe stops in `meson` with ``Package …

**Symptom:** The guppy Pantheon overlay probe stops in `meson` with ``Package `ibus-1.0' not found in specified Vala API directories or GObject-Introspection GIR directories`` (run 51635578770, [#5436](https://github.com/tuna-os/tunaOS/issues/5436))

**Measured cause:** `x11-wm/gala` depended on `app-i18n/ibus` without USE=vala. That flag is off by default in `::gentoo`, so ibus installs no `ibus-1.0.vapi`. From the sources (not seen in a run), the datetime indicator (`evolution-data-server`, `libical`) and quick settings (`accountsservice`) had the same gap.

**Fix:** Require `[vala]` in the ebuild and enable it in `PANTHEON_GENTOO_USE` of `scripts/probe-gentoo-overlay.sh`. The future pantheon profile needs the same list. The `gala` fix is proven: `gala` built in run 51712880820. The datetime indicator and quick settings were not compiled there, so their `[vala]` requirements are unproven.
