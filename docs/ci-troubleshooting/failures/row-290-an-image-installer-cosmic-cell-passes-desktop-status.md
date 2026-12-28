---
symptom: "An image-installer COSMIC cell passes `desktop-status` although `*-6-desktop-status.png` shows only the wallpaper, with no panel and no dock (`sailfin:cosmic`, both boot lanes); in 18 other cells a tour, Welcome Center or setup window covers the desktop picture (run 50838111534, [#6047](https://github.com/tuna-os/tunaOS/issues/6047))"
area: "installer"
legacy_row: 290
---

# An image-installer COSMIC cell passes `desktop-status` although `*-6-desktop-status.png` …

**Symptom:** An image-installer COSMIC cell passes `desktop-status` although `*-6-desktop-status.png` shows only the wallpaper, with no panel and no dock (`sailfin:cosmic`, both boot lanes); in 18 other cells a tour, Welcome Center or setup window covers the desktop picture (run 50838111534, [#6047](https://github.com/tuna-os/tunaOS/issues/6047))

**Measured cause:** Stage 6 asked only for a `cosmic-panel` process for COSMIC and never looked at the picture. The one desktop picture was taken before anyone closed the first-run windows. In the same run at least 98% of each panel row is one colour on `yellowfin:cosmic`, and at most 5% on `sailfin:cosmic`

**Fix:** `picture_verdict` fails a COSMIC cell with `the COSMIC panel is not on the screen` (`cosmic_panel`). After the verdict `first_run_picture` closes the first-run programs, presses Escape on GNOME, Tuna Desktop and niri, and takes `6-desktop`, which `scripts/desktop_screenshots.py` prefers. Why sailfin draws no panel is not fixed here
