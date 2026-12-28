---
symptom: "On a bootc system (measured on ostree) `update-aura` stops with `kernel 1 has no DTB directory`, and `boot.bin` never changes after `bootc upgrade` (scratch-root run of the pinned package, `tests/aurora_updater/bootbin.py`)"
area: "boot"
legacy_row: 268
---

# On a bootc system (measured on ostree) `update-aura` stops with …

**Symptom:** On a bootc system (measured on ostree) `update-aura` stops with `kernel 1 has no DTB directory`, and `boot.bin` never changes after `bootc upgrade` (scratch-root run of the pinned package, `tests/aurora_updater/bootbin.py`)

**Measured cause:** `update-aura` reads the BLS `version` field as a kernel release. ostree writes a deployment number there. No package hook runs on the machine either.

**Fix:** `install-aurora-bootbin.sh` points `update-aura` at `aurora_bootbin.py`, which reads the ostree or composefs deployments, and runs it at each boot (ADR 0020, "boot.bin on bootc").
