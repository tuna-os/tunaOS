---
symptom: "`dbus-run-session: command not found` (niri/cosmic)"
area: "desktop"
legacy_row: 5
---

# `dbus-run-session: command not found` (niri/cosmic)

**Symptom:** `dbus-run-session: command not found` (niri/cosmic)

**Root cause:** Same package gap, different binary

**Fix:** Spin up `dbus-daemon --session` directly instead of the wrapper
