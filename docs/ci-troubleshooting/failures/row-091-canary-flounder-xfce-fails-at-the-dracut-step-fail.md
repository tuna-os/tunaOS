---
symptom: "`canary flounder:xfce` fails at the dracut step: `FAIL: initrd-release PRETTY_NAME='', want 'Flounder (Initramfs)'` then `TUNAOS_INITRD_HOSTNAME_FAIL` (job 139438113439, kernel 6.12.118+deb13)."
area: "boot"
legacy_row: 91
---

# `canary flounder:xfce` fails at the dracut step …

**Symptom:** `canary flounder:xfce` fails at the dracut step: `FAIL: initrd-release PRETTY_NAME='', want 'Flounder (Initramfs)'` then `TUNAOS_INITRD_HOSTNAME_FAIL` (job 139438113439, kernel 6.12.118+deb13).

**Root cause:** Debian's dracut writes `usr/lib/initrd-release` with `NAME` but no `PRETTY_NAME`. `99tunaos-identity/module-setup.sh` rewrote the keys with `sed s/^PRETTY_NAME=.*/`, which does nothing when the line is absent.

**Fix:** The module deletes `NAME`, `PRETTY_NAME` and `DEFAULT_HOSTNAME` and appends all three. Regression: `tests/bats/test_initrd_hostname.bats` ("adds PRETTY_NAME when Debian's dracut writes none").
