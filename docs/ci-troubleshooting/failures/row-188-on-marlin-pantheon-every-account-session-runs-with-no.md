---
symptom: "On marlin:pantheon, every account session runs with no polkit authentication agent and no bluetooth daemon. Measured on `ghcr.io/tuna-os/marlin@sha256:5f45098a3b8d6d2e455bd2d146ae77c5e76ed06c0c273410bac6eba55b5ecfa0`: `systemctl --global is-enabled` reports `disabled` for `io.elementary.desktop.agent-polkit.service` and `io.elementary.bluetooth.service` ([#5650](https://github.com/tuna-os/tunaOS/issues/5650))"
area: "desktop"
legacy_row: 188
---

# On marlin:pantheon, every account session runs with no polkit authentication agent and no …

**Symptom:** On marlin:pantheon, every account session runs with no polkit authentication agent and no bluetooth daemon. Measured on `ghcr.io/tuna-os/marlin@sha256:5f45098a3b8d6d2e455bd2d146ae77c5e76ed06c0c273410bac6eba55b5ecfa0`: `systemctl --global is-enabled` reports `disabled` for `io.elementary.desktop.agent-polkit.service` and `io.elementary.bluetooth.service` ([#5650](https://github.com/tuna-os/tunaOS/issues/5650))

**Measured cause:** Arch's `pantheon-polkit-agent` 8.1.0-1 and `pantheon-bluetooth-daemon` 1.1.0-3 ship both unit files with `WantedBy=gnome-session-initialized.target`, but their PKGBUILDs only run `ninja install`/`meson install`: no `.wants` link, no package scriptlet, no XDG autostart entry, and nothing else starts the binaries. elementary OS does it differently: `pantheon-agent-polkit`'s postinst runs `deb-systemd-helper --user enable io.elementary.desktop.agent-polkit.service`, and Ubuntu's `io.elementary.bluetooth-daemon` ships `/etc/xdg/autostart/io.elementary.bluetooth.desktop`

**Fix:** `pantheon-session-user-units.sh` runs as part of `pantheon-session-setup` (the Arch path) and runs `systemctl --global enable` for each unit the image ships, then fails the build if `systemctl --global is-enabled` is not `enabled`. `verify-desktop-experience.sh` (pantheon) fails a shipped unit that is not enabled, and skips a unit the base does not install (gurnard has no bluetooth user unit because its daemon is autostarted). Test: `tests/regressions/test_issue_5650_*` runs the real helper and the real contract function with a fake systemctl
