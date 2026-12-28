---
symptom: "`dbus-uuidgen: command not found` (niri/cosmic)"
area: "desktop"
legacy_row: 4
---

# `dbus-uuidgen: command not found` (niri/cosmic)

**Symptom:** `dbus-uuidgen: command not found` (niri/cosmic)

**Root cause:** Some flavors don't transitively pull in the package providing `dbus-uuidgen`

**Fix:** Swapped to `systemd-machine-id-setup` (core systemd, always present)
