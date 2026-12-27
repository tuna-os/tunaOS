---
symptom: "The installed EL10 XFCE desktop (`yellowfin:xfce`, `albacore:xfce`, `skipjack:xfce`) runs on a private D-Bus. After a login, `ps -eZ` shows `dbus-run-session -- xfwl4` and a `dbus-daemon --session` in `unconfined_dbusd_t`, and xfce4-panel has `DBUS_SESSION_BUS_ADDRESS=unix:path=/tmp/dbus-...` (image-installer run 46795115142). Orca gets no AT-SPI bus, and apps do not share the user bus"
area: "installer"
legacy_row: 109
---

# The installed EL10 XFCE desktop (`yellowfin:xfce`, `albacore:xfce`, `skipjack:xfce`) runs …

**Symptom:** The installed EL10 XFCE desktop (`yellowfin:xfce`, `albacore:xfce`, `skipjack:xfce`) runs on a private D-Bus. After a login, `ps -eZ` shows `dbus-run-session -- xfwl4` and a `dbus-daemon --session` in `unconfined_dbusd_t`, and xfce4-panel has `DBUS_SESSION_BUS_ADDRESS=unix:path=/tmp/dbus-...` (image-installer run 46795115142). Orca gets no AT-SPI bus, and apps do not share the user bus

**Measured cause:** gtkgreet starts the line from `/etc/greetd/environments`, which was `startxfce4 --wayland xfwl4`. `startxfce4` in `xfce4-session-4.21.0-1.el10` sets `XFCE4_SESSION_COMPOSITOR="dbus-run-session -- ..."` for every `--wayland` start, also when the user bus is set. On that private bus SELinux stops the exec of `at-spi-bus-launcher` (row 106 of PR #5270, tunaOS#5269)

**Fix:** tunaOS#5281: `xfce-greeter.sh` sets the session entry to `/usr/libexec/tunaos/xfce-wayland-session xfwl4` (from `experiences/xfce/files`). It runs the XFCE xinitrc on `$XDG_RUNTIME_DIR/bus`. `verify-desktop-experience.sh` fails the build when the session list still starts `startxfce4 --wayland`. To check an image, run `cat /etc/greetd/environments`. To check a guest, run `ps -eZ \| grep dbus`
