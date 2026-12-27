---
symptom: "`verify-asahi-image.sh` reports `ok initramfs contains aurora bits` for an initramfs that has none of the firmware files ([#6090](https://github.com/tuna-os/tunaOS/issues/6090))"
area: "boot"
legacy_row: 261
---

# `verify-asahi-image.sh` reports `ok initramfs contains aurora bits` for an initramfs that …

**Symptom:** `verify-asahi-image.sh` reports `ok initramfs contains aurora bits` for an initramfs that has none of the firmware files ([#6090](https://github.com/tuna-os/tunaOS/issues/6090))

**Measured cause:** The check ran `lsinitrd ... \| grep -q aurora`. The header (`Image: /.../usr/lib/modules/<kver>/initramfs.img`) and every module path carry the kernel version, which contains `aurora`. So it could not fail. A stub `lsinitrd` that printed only the header gave 0 failed.

**Fix:** Match files that only the dracut module installs: `usr/share/aurora-vendor-firmware/functions.sh` and `load-aurora-firmware.sh` (from `99aurora-firmware/module-setup.sh`, package `aurora-vendor-firmware` 20261207-3). Never match a word that is part of the kernel version. The asahi profile still matches `asahi`, which has the same weakness on Fedora.
