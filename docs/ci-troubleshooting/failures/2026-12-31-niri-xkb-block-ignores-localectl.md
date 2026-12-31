---
symptom: "localectl set-x11-keymap"
area: "desktop"
---

# niri types US although the installer or `localectl` chose another layout

**Symptom.** On a TunaOS niri image the session keeps the US layout after
`localectl set-x11-keymap de`, both on live media and on the installed system.
The console and the LUKS prompt use the chosen layout, so a passphrase typed
with `y`, `z` or symbols may not match.

**Cause.** `system_files/usr/share/niri/config.kdl` set `rules "evdev"` and
`model "pc105"` in `input { keyboard { xkb { } } }`. niri 26.04 asks
systemd-localed only when the whole block is unset (`src/niri.rs`,
`if xkb == Xkb::default()`, and `on_locale1_msg`: "ignoring locale1 xkb change
because niri config has xkb settings"). Read from the source; not reproduced on
a booted image.

**Fix.** The block is empty. `evdev` and `pc105` are the XKB defaults, so
nothing else changes. `tests/test_niri_config_follows_the_system_keyboard.py`
keeps it so. A user config that names any xkb setting still overrides localed.
