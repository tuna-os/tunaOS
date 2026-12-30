---
symptom: "A `sailfin` medium finds the disk, and the install then stops at the partition step: `systemd-repart failed: systemd-repart: exit status 1: Informing kernel about changed partitions...` (runs 46817427081, 46817453360). After the failure, `vda` has no partitions"
area: "installer"
legacy_row: 114
---

# A `sailfin` medium finds the disk, and the install then stops at the partition step …

**Symptom:** A `sailfin` medium finds the disk, and the install then stops at the partition step: `systemd-repart failed: systemd-repart: exit status 1: Informing kernel about changed partitions...` (runs 46817427081, 46817453360). After the failure, `vda` has no partitions

**Measured cause:** fishermand reports the last line of stderr only. The real error is at debug level: `Shared library 'libtss2-tcti-device.so.0' is not available` and `TPM TCTI driver not available` (run 46832602750, `SYSTEMD_LOG_LEVEL=debug`). systemd loads that library with dlopen(), and openSUSE's `tpm2.0-tools` does not pull in `libtss2-tcti-device0`

**Fix:** tunaOS#5307: `Containerfile.opensuse` installs `libtss2-tcti-device0` and checks the initramfs for it. `installer-medium/live-tpm2-tcti.sh` installs it on the medium when the cell image has none. When a repart error has no message, run repart with `SYSTEMD_LOG_LEVEL=debug`
