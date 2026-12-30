---
symptom: "An untouched Marlin Tuna VM reaches a GDM username prompt with no account to select (tuna-desktop native diagnosis [41260572254](https://github.com/tuna-os/tuna-desktop/actions/runs/41260572254), pristine disk SHA256 `c004aaae1dcf41d005813d21b222bf7a70e9dbc20cb0337733ff9feca6c8bcf4`)"
area: "desktop"
---

# An untouched Marlin Tuna VM reaches a GDM username prompt with no account to select …

**Symptom:** An untouched Marlin Tuna VM reaches a GDM username prompt with no account to select (tuna-desktop native diagnosis [41260572254](https://github.com/tuna-os/tuna-desktop/actions/runs/41260572254), pristine disk SHA256 `c004aaae1dcf41d005813d21b222bf7a70e9dbc20cb0337733ff9feca6c8bcf4`)

**Measured cause:** The signed image has no normal users, a locked root and no `gnome-initial-setup` package. GDM's stock no-account setup requires the distribution's `gnome-initial-setup.session`; GDM alone does not supply that session.

**Fix:** The native Arch Tuna profile includes `gnome-initial-setup`. It leaves GDM's Tuna fallback/session templates and password-required wheel policy unchanged; there are no default credentials or SSH keys. Release qualification must use a normal trusted image rebuild and demonstrate pristine setup, a real passworded Tuna account, password-required administrator elevation, logout/login and reboot persistence. A package-resolution test or a greeter frame is not that qualification.
