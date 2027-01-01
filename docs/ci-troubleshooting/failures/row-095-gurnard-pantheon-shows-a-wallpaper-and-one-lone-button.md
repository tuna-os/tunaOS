---
symptom: "`gurnard:pantheon` shows a wallpaper and one lone `+` button, with no top bar and no dock launchers (runs 46122173243 and 46127802718). The processes `gala`, `wingpanel` and `io.elementary.dock` all run, so the harness passed the stage"
area: "desktop"
legacy_row: 95
---

# `gurnard:pantheon` shows a wallpaper and one lone `+` button, with no top bar and no dock …

**Symptom:** `gurnard:pantheon` shows a wallpaper and one lone `+` button, with no top bar and no dock launchers (runs 46122173243 and 46127802718). The processes `gala`, `wingpanel` and `io.elementary.dock` all run, so the harness passed the stage

**Measured cause:** The image held `gala`, `wingpanel` and the greeter, and nothing else. `wingpanel` logged `Unable to scan indicators folder`, and the dock logged `dock_app_system_add_app 'app_info != NULL'` because no launcher had a `.desktop` file (tunaOS#5149)

**Fix:** tunaOS#5150 adds `pantheon-shell`, the eight indicators, `io.elementary.quick-settings`, `elementary-artwork`, `io.elementary.settings` and the apps behind the dock. `tests/test_pantheon_shell_packages.py` pins the list. The stage now reads the picture and counts the dock launchers (#5160)
