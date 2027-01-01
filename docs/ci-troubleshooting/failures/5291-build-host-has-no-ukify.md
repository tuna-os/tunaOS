---
symptom: "ukify: command not found"
area: "installer"
---

# The build host of a sealed-UKI medium has no ukify

**Symptom:** `ukify: command not found` (image-installer run 46970920435, `icefish:gnome`).

**Measured cause:** `build-live-addon.sh` builds the live addon with ukify and its addon stub. The hosted Ubuntu runner has neither.

**Fix:** `image-installer.yml` installs `systemd-ukify` and `systemd-boot-efi` in "Prepare host".
