---
symptom: "`dbus-daemon: command not found` (niri/cosmic)"
area: "desktop"
legacy_row: 6
---

# `dbus-daemon: command not found` (niri/cosmic)

**Symptom:** `dbus-daemon: command not found` (niri/cosmic)

**Root cause:** The gap was the whole `dbus` package, not just specific binaries

**Fix:** Added `dbus-daemon` to `10-base-packages.sh` (both apt and dnf)
