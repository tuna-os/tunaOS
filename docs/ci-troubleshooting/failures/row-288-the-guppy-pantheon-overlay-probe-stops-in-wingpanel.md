---
symptom: "The guppy Pantheon overlay probe stops in `wingpanel-indicator-ayatana` configure with `FATAL: cmake_src_prepare (or cmake_prepare) has not been run`, and 2 rows do not pass, one of them `whole set` (run 51834605161, [#5436](https://github.com/tuna-os/tunaOS/issues/5436))"
area: "desktop"
legacy_row: 288
---

# The guppy Pantheon overlay probe stops in `wingpanel-indicator-ayatana` configure with …

**Symptom:** The guppy Pantheon overlay probe stops in `wingpanel-indicator-ayatana` configure with `FATAL: cmake_src_prepare (or cmake_prepare) has not been run`, and 2 rows do not pass, one of them `whole set` (run 51834605161, [#5436](https://github.com/tuna-os/tunaOS/issues/5436))

**Measured cause:** The ebuild replaced `src_prepare` without calling `cmake_src_prepare`. Calling it is not enough: release 2.0.3 is archived and asks for `wingpanel-2.0` and `libindicator3`, and it uses `Wingpanel.Widgets.Button`, which Wingpanel 8 removed

**Fix:** `files/wingpanel-8.patch` ports it to meson, Wingpanel 8 and `libayatana-indicator`. It compiled against the Fedora 44 headers of both, and Portage built it in probe run 51871970108. It shows indicators only with `libapplication.so`, which `::gentoo` does not ship. `tests/test_gentoo_overlay_pantheon_ebuilds.py`
