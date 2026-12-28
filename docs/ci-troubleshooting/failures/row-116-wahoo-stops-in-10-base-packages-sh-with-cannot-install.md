---
symptom: "`wahoo` stops in `10-base-packages.sh` with `cannot install both fwupd-2.1.10-1.eln160 ... and fwupd-2.1.10-1.eln159 from @System` (jobs 141641404531, 142859065939)"
area: "build"
legacy_row: 116
---

# `wahoo` stops in `10-base-packages.sh` with …

**Symptom:** `wahoo` stops in `10-base-packages.sh` with `cannot install both fwupd-2.1.10-1.eln160 ... and fwupd-2.1.10-1.eln159 from @System` (jobs 141641404531, 142859065939)

**Measured cause:** The pinned `eln-bootc` has `fwupd-plugin-uefi-capsule-data` eln159, which requires the same `fwupd`. `eln-baseos` has `fwupd` eln160 and no capsule-data package

**Fix:** The ELN branch removes `fwupd-plugin-uefi-capsule-data` while no repository has it. If a different subpackage pins `fwupd`, run `dnf repoquery` on that subpackage
