---
symptom: "On the medium of `bonito:gnome` and `wahoo:gnome`, \"Welcome to Bonito / Skip / Take Tour\" covers gnome-setup from `usb-1-live-boot.png` on. The walk logs `gi.repository.GLib.GError: atspi_error` on the disk row and ends with \"the install did not start after 20 steps\" (image-installer run 46703632252)"
area: "installer"
legacy_row: 118
---

# On the medium of `bonito:gnome` and `wahoo:gnome`, "Welcome to Bonito / Skip / Take Tour" …

**Symptom:** On the medium of `bonito:gnome` and `wahoo:gnome`, "Welcome to Bonito / Skip / Take Tour" covers gnome-setup from `usb-1-live-boot.png` on. The walk logs `gi.repository.GLib.GError: atspi_error` on the disk row and ends with "the install did not start after 20 steps" (image-installer run 46703632252)

**Measured cause:** gnome-shell reads `org.gnome.shell welcome-dialog-last-shown-version` at startup and opens the dialog when `org.gnome.Tour.desktop` exists. The autostart launcher set the key with `gsettings` after that. Only Fedora-family cells have the tour app: `gnome-shell` recommends `gnome-tour`, and the EL10 cells show no dialog

**Fix:** tunaOS#5260: the hook `40-gnome-live-settings` compiles the key into the live user's dconf database before the display manager starts. It does not use a gschema override, because the installer copies the medium and the override reaches every installed system
