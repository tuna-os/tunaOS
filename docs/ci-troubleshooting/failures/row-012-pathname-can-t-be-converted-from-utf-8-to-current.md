---
symptom: "`Pathname can't be converted from UTF-8 to current locale`"
area: "general"
legacy_row: 12
---

# `Pathname can't be converted from UTF-8 to current locale`

**Symptom:** `Pathname can't be converted from UTF-8 to current locale`

**Root cause:** Minimal containers (grouper/apt) have no locale beyond POSIX/C (strictly ASCII); glib's path handling requires a UTF-8-capable locale even for ASCII paths

**Fix:** `export LANG=LC_ALL=C.UTF-8` before any flatpak/glib calls in `customize-live.sh`
