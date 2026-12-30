---
symptom: "The XFCE live medium on EL10 (`yellowfin:xfce`) shows the installer Welcome page, but `installer-pages` fails with `the install did not start after 0 steps; last page: []` (image-installer run 46740181395). The guest journal has `Activated service 'org.a11y.Bus' failed: Failed to execute program org.a11y.Bus: Permission denied` and `AT-SPI: Error retrieving accessibility bus address`, and no AVC line"
area: "installer"
legacy_row: 121
---

# The XFCE live medium on EL10 (`yellowfin:xfce`) shows the installer Welcome page, but …

**Symptom:** The XFCE live medium on EL10 (`yellowfin:xfce`) shows the installer Welcome page, but `installer-pages` fails with `the install did not start after 0 steps; last page: []` (image-installer run 46740181395). The guest journal has `Activated service 'org.a11y.Bus' failed: Failed to execute program org.a11y.Bus: Permission denied` and `AT-SPI: Error retrieving accessibility bus address`, and no AVC line

**Measured cause:** The greetd command was `dbus-run-session startxfce4 --wayland xfwl4`, and startxfce4 adds a second `dbus-run-session`. The private `dbus-daemon` runs as `unconfined_dbusd_t`. The policy changes its exec of `/usr/libexec/at-spi-bus-launcher` (`gnome_atspi_exec_t`) to `gnome_atspi_t`, and only `system_r` may hold that type. The context `unconfined_u:unconfined_r:gnome_atspi_t` is invalid, so execve fails with EACCES. The kernel logs SELINUX_ERR, not an AVC. The e2e driver also reads the tree through `$XDG_RUNTIME_DIR/bus`, the user bus

**Fix:** tunaOS#5269: the greetd command runs `/usr/lib/medium-live/xfce-wayland-session`. It sets what `startxfce4 --wayland` sets and runs the XFCE xinitrc on the user bus. dbus-broker then starts `org.a11y.Bus` through `at-spi-dbus-bus.service` in `unconfined_t`, as on GNOME and KDE. To check a policy, run `seinfo -r unconfined_r -x policy.35` and `sesearch -T -t gnome_atspi_exec_t policy.35`
