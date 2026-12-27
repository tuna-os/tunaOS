---
symptom: "An installed `albacore:kde` shows a black screen after the login: no wallpaper, no panel. The journal has `plasmashell: requesting unexisting screen geometry -1` and `Unknown or unsupported background type for /usr/share/wallpapers/TunaOS/contents/images/`. The harness reported stages 5 and 6 as passed on a black picture (run 46083819054)"
area: "desktop"
legacy_row: 92
---

# An installed `albacore:kde` shows a black screen after the login: no wallpaper, no panel. …

**Symptom:** An installed `albacore:kde` shows a black screen after the login: no wallpaper, no panel. The journal has `plasmashell: requesting unexisting screen geometry -1` and `Unknown or unsupported background type for /usr/share/wallpapers/TunaOS/contents/images/`. The harness reported stages 5 and 6 as passed on a black picture (run 46083819054)

**Measured cause:** The TunaOS Plasma wallpaper package had no image named `WIDTHxHEIGHT.jpg`. Plasma on Fedora falls back to its default wallpaper. Plasma 6.7.5 on EL10 leaves the desktop and the panel black. One run with a temporary link to `1920x1080.jpg` passed all seven stages (46161253862)

**Fix:** tunaOS#5159 names the link `1920x1080.jpg`; `tests/bats/test_wallpaper_contract.bats` pins it. An image that was built before 444f2c9e3 keeps the defect until the next build. `albacore:kde` was rebuilt (run 46169074874). The other EL10 KDE cells are not, and no run has measured them. The harness now fails a stage 5, 6 or 7 on a blank picture (#5139)
