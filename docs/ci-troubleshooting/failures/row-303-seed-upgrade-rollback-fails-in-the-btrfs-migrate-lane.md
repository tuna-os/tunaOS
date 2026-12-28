---
symptom: "`seed-upgrade-rollback` fails in the `btrfs_migrate` lane with `initializing source docker://ghcr.io/tuna-os/bonito@sha256:...` (`skopeo copy` of the baseline; [#6199](https://github.com/tuna-os/tunaOS/issues/6199), PR #6355, run 51989397516, after `seed-switch-rollback` passed)"
area: "workflow"
legacy_row: 303
---

# `seed-upgrade-rollback` fails in the `btrfs_migrate` lane with …

**Symptom:** `seed-upgrade-rollback` fails in the `btrfs_migrate` lane with `initializing source docker://ghcr.io/tuna-os/bonito@sha256:...` (`skopeo copy` of the baseline; [#6199](https://github.com/tuna-os/tunaOS/issues/6199), PR #6355, run 51989397516, after `seed-switch-rollback` passed)

**Measured cause:** The record took the baseline from the digest that `bootc status` reports as booted. The migrated system boots the medium's own unpublished build (`.github/workflows/image-installer.yml`), so GHCR has no manifest for that digest and `skopeo copy docker://...@<baseline>` cannot read it. The candidate digest is a published image, which `seed-switch-rollback` pulled, so that fill is not affected.

**Fix:** `upgrade_and_roll_back` in `scripts/installer-e2e/run_e2e.py` exports the booted deployment with `bootc image copy-to-storage --target localhost/e2e-upgrade-baseline`, copies it with `skopeo copy containers-storage:... oci:<layout>`, removes the storage image, and keeps the last 3000 characters of the output of each step in the record. `tests/test_installer_e2e_harness.py` fails the record when `copy-to-storage` fails. Run 51994636608 confirmed the fix on a real guest: `seed-upgrade-rollback` passed, with `bootc image copy-to-storage` and `skopeo` output in the record.
