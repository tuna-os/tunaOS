---
symptom: "`scripts/iso-e2e.sh` or `corral-boot-gate.sh` fails with `ERROR: the image has tunaos-e2e-runtime-checks.service (e2e_checks=installed), but no TUNAOS_INSTALL_CHECKS_RESULT reached the serial console`"
area: "installer"
---

# `scripts/iso-e2e.sh` or `corral-boot-gate.sh` fails with …

**Symptom:** `scripts/iso-e2e.sh` or `corral-boot-gate.sh` fails with `ERROR: the image has tunaos-e2e-runtime-checks.service (e2e_checks=installed), but no TUNAOS_INSTALL_CHECKS_RESULT reached the serial console`

**Measured cause:** The checks unit runs only when the boot has the system credential or the kernel argument `tunaos.e2e` ([#5193](https://github.com/tuna-os/tunaOS/issues/5193)). A user's boot must not print CI output. The desktop contract marker says `e2e_checks=installed`, so the harness knows the checks must report. The boot did not get either marker, or the unit did not finish.

**Fix:** Pass `-smbios type=11,value=io.systemd.credential:tunaos.e2e=1` to QEMU (`E2E_CREDENTIAL_ARGS` in `iso-e2e.sh`) or the argument `tunaos.e2e` (`--karg tunaos.e2e` in `corral-boot-gate.sh`). `test_issue_5193_e2e_checks_do_not_run_on_user_boots.py` holds both.
