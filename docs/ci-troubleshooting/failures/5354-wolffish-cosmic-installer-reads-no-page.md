---
symptom: "The `wolffish:cosmic` installer is on screen, but installer-pages fails with `the install did not start after 0 steps; last page: []` ([#5354](https://github.com/tuna-os/tunaOS/issues/5354))"
area: "installer"
---

# `wolffish:cosmic`: the installer is on screen and the harness reads no page

**Symptom:** The `wolffish:cosmic` installer is on screen, but installer-pages fails with `the install did not start after 0 steps; last page: []` ([#5354](https://github.com/tuna-os/tunaOS/issues/5354))

The job log has `atspi: no application tree for any of 'org.tunaos.InstallerCosmic', …` on USB and CD, after a passed live boot. The stopped screenshot shows the installer's first page.

**Measured cause:** Image installer run 53109601687 (main at df90fad44). Every AT-SPI dump in the guest ended with `ImportError: Typelib file for namespace 'GObject', version '2.0' not found` on both lanes (`e2e.log`: 395 on USB, 394 on CD). The application name in the later message is not the cause: the dump stopped at the import, before it looked for an application. Orca imports Atspi the same way, so it could not start either.

The `cosmic-wolfi` apk list had none of the packages with those typelibs. Wolfi's index on 2027-01-01 has `GObject-2.0.typelib` in `glib-gir`, `Atspi-2.0.typelib` in `at-spi2-core`, and `DBus-1.0.typelib` in `gobject-introspection-typelibs`, which `gobject-introspection-dev` depends on. The Wolfi XFCE and niri lists already had the three names ([#5352](https://github.com/tuna-os/tunaOS/issues/5352)).

**Fix:** add `at-spi2-core`, `glib-gir` and `gobject-introspection-dev` to `[desktops.cosmic-wolfi.packages.apk]`. Test: `tests/regressions/test_issue_5354_wolffish_cosmic_ships_the_glib_typelibs.py`.

The install and the installed session are unproven until a run passes with an image built from this list.
