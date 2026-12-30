---
symptom: "`snapper:gnome` installer cell, TPM2 install: `install failed step=partition reason=repart_failed message=\"systemd-repart failed: systemd-repart: exit status 1: Informing kernel about changed partitions...\"`. gnome-setup shows `systemd-sysinstall failed: io.systemd.System (EIO)`. lsblk shows the target disk with no partitions (runs 47576303362, 48206376855, 48214067693, [#5593](https://github.com/tuna-os/tunaOS/issues/5593))"
area: "installer"
legacy_row: 139
---

# `snapper:gnome` installer cell, TPM2 install …

**Symptom:** `snapper:gnome` installer cell, TPM2 install: `install failed step=partition reason=repart_failed message="systemd-repart failed: systemd-repart: exit status 1: Informing kernel about changed partitions..."`. gnome-setup shows `systemd-sysinstall failed: io.systemd.System (EIO)`. lsblk shows the target disk with no partitions (runs 47576303362, 48206376855, 48214067693, [#5593](https://github.com/tuna-os/tunaOS/issues/5593))

**Measured cause:** The medium's pinned systemd-repart dlopen()s `libtss2-esys.so.0`, `-rc`, `-mu` and `-tcti-device.so.0` for `Encrypt=key-file+tpm2`. The core26-desktop base has none of them. repart printed `Shared library 'libtss2-esys.so.0' is not available` and `Failed to encrypt device: Operation not supported`. Then its error path rescanned the disk, so the last stderr line was the rescan message, and the table was never written. fishermand keeps only the last stderr line. Reproduced in `ghcr.io/tuna-os/snapper:gnome` with the pinned repart, a loop device and a vTPM: with the four libraries added, repart writes the table and exits 0

**Fix:** `snapper/payload.sh` carries the four libtss2 packages into the image, for the live medium and the installed system. The build fails if one is missing. The initramfs adds the `crypt`, `systemd-cryptsetup` and `tpm2-tss` dracut modules and no longer omits `tpm2-tss`. Before, it had no systemd-cryptsetup and no libtss2, as wolffish had in #5354. `extract-kernel.sh` runs `verify-initramfs-tpm2.sh` and checks systemd-cryptsetup and the four libraries in the initramfs. The error line before `Informing kernel about changed partitions...` is the real reason: installer#547 logs repart's last 60 stderr lines at WARN in the fishermand journal. Tests: `tests/regressions/test_issue_5593_*.py`
