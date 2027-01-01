---
symptom: "A Debian or Ubuntu build stops after dracut with `TUNAOS_INITRD_HOSTNAME_FAIL` and `initrd-release PRETTY_NAME='', want 'Flounder (Initramfs)'`, or `PRETTY_NAME='Grouper dracut-110-11ubuntu0.1 (Initramfs)'` (canary flounder:xfce job 139635717891, grouper:tuna 139650727965, gurnard:tuna 139648017449; [#5029](https://github.com/tuna-os/tunaOS/issues/5029))"
area: "boot"
---

# A Debian or Ubuntu build stops after dracut with `TUNAOS_INITRD_HOSTNAME_FAIL` and …

**Symptom:** A Debian or Ubuntu build stops after dracut with `TUNAOS_INITRD_HOSTNAME_FAIL` and `initrd-release PRETTY_NAME='', want 'Flounder (Initramfs)'`, or `PRETTY_NAME='Grouper dracut-110-11ubuntu0.1 (Initramfs)'` (canary flounder:xfce job 139635717891, grouper:tuna 139650727965, gurnard:tuna 139648017449; [#5029](https://github.com/tuna-os/tunaOS/issues/5029))

**Measured cause:** Debian's dracut writes no `PRETTY_NAME` line into `initrd-release`, and `99tunaos-identity` only substituted lines that exist, so the name stayed empty. The Ubuntu bootc path builds its initramfs in `bootc/finalize.sh`, which did not run `initrd-hostname.sh`, so the module was not installed and dracut's own name with its version stayed.

**Fix:** [#4989](https://github.com/tuna-os/tunaOS/pull/4989): the module deletes the `NAME`, `PRETTY_NAME` and `DEFAULT_HOSTNAME` lines and appends its own; `finalize.sh` runs `initrd-hostname.sh` before dracut. A new dracut call on any family must install the module first. Do not relax the check. Test: `tests/regressions/test_issue_5029_debian_and_ubuntu_initramfs_names_the_variant.py`.
