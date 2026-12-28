---
symptom: "flounder-sid `xfce` stops in the desktop stage with `ERROR: expected one DEFAULT_BACKDROP string in /usr/bin/xfdesktop, found 2`, and `xfce-nvidia` fails in the same run ([#6174](https://github.com/tuna-os/tunaOS/issues/6174), run 51638902193)"
area: "nvidia"
---

# flounder-sid `xfce` stops in the desktop stage with …

**Symptom:** flounder-sid `xfce` stops in the desktop stage with `ERROR: expected one DEFAULT_BACKDROP string in /usr/bin/xfdesktop, found 2`, and `xfce-nvidia` fails in the same run ([#6174](https://github.com/tuna-os/tunaOS/issues/6174), run 51638902193)

**Measured cause:** Debian sid moved to `xfdesktop4` 4.21.2-1 (in the archive 2026-12-24). Its binary also holds `/usr/share/backgrounds/xfce/xfce-teal.jpg`, a legacy name that `fixup_image_filename` migrates to svg. The default is still `/usr/share/images/desktop-base/default`.

**Fix:** `xfce_default_backdrop` and `verify-branding-xfce.sh` exclude that name. To measure a new version, unpack the `.deb` and run `verify-desktop-wallpaper.sh --xfce-default-backdrop --root <dir>`.
