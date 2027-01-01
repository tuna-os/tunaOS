---
symptom: "Image installer, `albacore:gnome`: gnome-setup stays on \"Installing Bootloader\" after the daemon logged `install complete`; the journal has `panicked at src/main.rs:98: ... Os { code: 2, kind: NotFound }` (run 45636360063)"
area: "installer"
---

# Image installer, `albacore:gnome`: gnome-setup stays on "Installing Bootloader" after the …

**Symptom:** Image installer, `albacore:gnome`: gnome-setup stays on "Installing Bootloader" after the daemon logged `install complete`; the journal has `panicked at src/main.rs:98: ... Os { code: 2, kind: NotFound }` (run 45636360063)

**Measured cause:** The image has `/var/run` as a directory, not the link to `/run`, so the default system bus address `/var/run/dbus/system_bus_socket` does not exist. tmpfiles does not replace a directory

**Fix:** The live layer makes the link (`Containerfile.live`); #5005 for the image build
