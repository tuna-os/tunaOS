---
symptom: "`grouper:cosmic` `Image installer` fails stage 6 on usb and cdrom with `the picture is no desktop: the COSMIC panel is not on the screen` while the picture shows the panel; stage 7 says `stage 6 saw no desktop` (#6302, run 53136027241)"
area: "installer"
---

# The harness does not see a COSMIC panel over a bright wallpaper

**Symptom:** `grouper:cosmic` `Image installer` fails stage 6 on usb and cdrom with `the picture is no desktop: the COSMIC panel is not on the screen` while the picture shows the panel; stage 7 says `stage 6 saw no desktop` (#6302, run 53136027241)

**Measured cause:** a harness defect. The `6-desktop-status` pictures of both lanes were opened and show the panel and the dock, and the shell diagnostics list `cosmic-panel` and its applets. The panel is translucent and the wallpaper is bright: of rows 1, 3, 5 and 29, 16-17% was within ±6 of the bar's median colour, 58-63% within ±18 and 86-88% within ±40 (the check needs 75%, and looked no further than ±18). All columns change between rows 31 and 32; on the greeter of the same run 2% do.

**Fix:** `cosmic_panel` also accepts a bar within ±40 when at least 95% of the columns have the bottom edge. Test: `tests/regressions/test_issue_6302_grouper_cosmic_panel.py`.

**Not proven:** the failed desktop check skipped the language-page walk, so the language page of a booted `grouper:cosmic` is still unproven.
