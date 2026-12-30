---
symptom: "A COSMIC, XFCE or Pantheon build stops in the desktop stage with `TUNAOS_DESKTOP_WALLPAPER_FAIL desktop=<desktop>`; a `FAIL:` line above it names the consumer, for example `xfdesktop DEFAULT_BACKDROP: /usr/share/backgrounds/xfce/xfce-x.svg resolves to /usr/share/backgrounds/xfce/xfce-x.svg`"
area: "desktop"
---

# A COSMIC, XFCE or Pantheon build stops in the desktop stage with …

**Symptom:** A COSMIC, XFCE or Pantheon build stops in the desktop stage with `TUNAOS_DESKTOP_WALLPAPER_FAIL desktop=<desktop>`; a `FAIL:` line above it names the consumer, for example `xfdesktop DEFAULT_BACKDROP: /usr/share/backgrounds/xfce/xfce-x.svg resolves to /usr/share/backgrounds/xfce/xfce-x.svg`

**Measured cause:** `verify-desktop-wallpaper.sh` found a default that does not resolve to `tunaos-default.jpg`. Usual causes: a package step ran after `<desktop>-set-branding.sh` and put its file back; a new xfdesktop has more than one `/usr/share` string (`expected one DEFAULT_BACKDROP string`); the check does not know the display manager or greeter (`which this check does not know`). Measured before the fix on yellowfin:xfce (d54be5f) and gurnard:pantheon (13bed63).

**Fix:** Run `<desktop>-set-branding.sh` after the last package step. For a new xfdesktop string, find which one is DEFAULT_BACKDROP, then add the others to the exclusion list in `xfce_default_backdrop`. For a new greeter, add a branch to `check_greeter` that reads what that greeter draws.
