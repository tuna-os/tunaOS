---
symptom: "Stage 7 (`switch-rollback`) of an `image-installer` run says `pass`, but its picture shows only the boot splash (`usb-7-switch-rollback.png`, `albacore:gnome`, [run 51318804315](https://github.com/tuna-os/tunaOS/actions/runs/51318804315), [#4955](https://github.com/tuna-os/tunaOS/issues/4955))"
area: "installer"
legacy_row: 252
---

# Stage 7 (`switch-rollback`) of an `image-installer` run says `pass`, but its picture …

**Symptom:** Stage 7 (`switch-rollback`) of an `image-installer` run says `pass`, but its picture shows only the boot splash (`usb-7-switch-rollback.png`, `albacore:gnome`, [run 51318804315](https://github.com/tuna-os/tunaOS/actions/runs/51318804315), [#4955](https://github.com/tuna-os/tunaOS/issues/4955))

**Measured cause:** The harness took the picture as soon as SSH answered with a new boot id and the right digest. sshd can answer before the greeter exists. `settled_shot` takes a picture again only when it is blank, and a splash is not blank.

**Fix:** `greeter_shot` in `scripts/installer-e2e/run_e2e.py` waits up to 300 s for a greeter or a session on seat0 before each stage 7 picture, and records the answers in `greeter-wait`. No greeter, or a first-boot wizard on seat0, fails the stage. Confirmed: run 51590463938 (`albacore:gnome`, 2026-12-24) shows the login screen in the rollback picture on USB and CD. Tests: `test_stage_7_*` in `tests/test_installer_e2e_harness.py`.
