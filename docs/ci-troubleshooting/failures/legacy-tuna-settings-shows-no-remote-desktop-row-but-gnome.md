---
symptom: "Tuna Settings shows no Remote Desktop row, but GNOME Control Center is installed ([tuna-desktop#358](https://github.com/tuna-os/tuna-desktop/issues/358))"
area: "desktop"
---

# Tuna Settings shows no Remote Desktop row, but GNOME Control Center is installed …

**Symptom:** Tuna Settings shows no Remote Desktop row, but GNOME Control Center is installed ([tuna-desktop#358](https://github.com/tuna-os/tuna-desktop/issues/358))

**Measured cause:** The GNOME package lists in `tunaos.toml` include `gnome-remote-desktop`. Each `desktops.tuna` list did not. Settings hides the row when the service is not installed. An earlier Marlin RDP test used a service that was installed by hand.

**Fix:** Each Tuna package list now requires the `gnome-remote-desktop` package of the distribution. The image keeps the upstream units, polkit rules and credential store. The image does not start a network listener and has no credentials. After the image gates, test the signed image with FreeRDP: good and bad credentials, trusted and wrong TLS, Settings and GDM remote login.
