---
symptom: "The guppy Pantheon overlay probe stops in `wingpanel` configure with `No supported mutter library found!`, and `emerge --keep-going` drops every package that needs `wingpanel` (runs 51692713108, 2026-12-25, and 51712880820, [#5436](https://github.com/tuna-os/tunaOS/issues/5436))"
area: "desktop"
legacy_row: 282
---

# The guppy Pantheon overlay probe stops in `wingpanel` configure with …

**Symptom:** The guppy Pantheon overlay probe stops in `wingpanel` configure with `No supported mutter library found!`, and `emerge --keep-going` drops every package that needs `wingpanel` (runs 51692713108, 2026-12-25, and 51712880820, [#5436](https://github.com/tuna-os/tunaOS/issues/5436))

**Measured cause:** `wingpanel` 8.0.4 `wingpanel-interface/meson.build` accepts libmutter-13 to 16 (mutter 45-48). `::gentoo` gave mutter 50.6 (libmutter-18), and the ebuild allowed any mutter from 45 up

**Fix:** `files/mutter-50.patch` adds mutter 49 and 50, the ebuild takes `vapi/` from upstream commit `8bc5eeb8`, and `DEPEND` stops below mutter 51. An audit of each release's meson files also added dependencies the probe could not report, because it never configured the dropped packages or another package in the set supplied them (`wingpanel` on `gala`, `gala` on granite 7). Reading the sources of the dropped `wingpanel-quick-settings` also showed `Pk.*` calls left after its PackageKit dependency was patched out; the patch now removes them too. In run 51692713108, 12 packages were dropped this way and not compiled; that run also failed `gala` on row 265's `ibus-1.0` error, because it started before that fix merged; `gala` built in run 51712880820. The `wingpanel` fix is unproven until a new probe run
