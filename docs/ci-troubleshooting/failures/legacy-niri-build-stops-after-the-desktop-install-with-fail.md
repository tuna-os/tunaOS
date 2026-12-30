---
symptom: "niri build stops after the desktop install with `FAIL: /var/cache/dms-greeter/session.json comes from tmpfiles:L:…, which does not exist` or `FAIL: …/danklogonormal.svg is not /usr/share/pixmaps/tunaos.svg`, then `TUNAOS_DMS_GREETER_FAIL`. Before the check, bonito:niri's first-boot greeter drew grey bands and DMS's mascot (strict run 44851254596, `walkthrough-niri-07.png`)"
area: "installer"
---

# niri build stops after the desktop install with …

**Symptom:** niri build stops after the desktop install with `FAIL: /var/cache/dms-greeter/session.json comes from tmpfiles:L:…, which does not exist` or `FAIL: …/danklogonormal.svg is not /usr/share/pixmaps/tunaos.svg`, then `TUNAOS_DMS_GREETER_FAIL`. Before the check, bonito:niri's first-boot greeter drew grey bands and DMS's mascot (strict run 44851254596, `walkthrough-niri-07.png`)

**Measured cause:** The DMS greeter reads `wallpaperPath` from `<cache dir>/session.json`. With none, it draws DankBackdrop and `assets/danklogonormal.svg` (DankMaterialShell v1.6.3 `quickshell/Widgets/DankBackdrop.qml:52`). Zirconium's `99-dms-greeter.conf`, installed by `install-zirconium.sh`, linked `session.json` into `/usr/share/zirconium/zdots`. We ship that directory empty, so the link dangled.

**Fix:** `install-zirconium.sh` no longer installs `99-dms-greeter.conf`. `dms-greeter-set-branding.sh` links `session.json` to `/usr/share/tunaos/dms-greeter/session.json` and points the mark at the variant logo. If the check fails, find the earlier-named tmpfiles file that claims `session.json`, or the step that replaced the greeter's QML tree after the setter ran. Bats test `test_dms_greeter_branding.bats`.
