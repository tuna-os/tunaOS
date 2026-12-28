---
symptom: "A build stops in `90-image-info.sh` with `ERROR: verify-installer-catalog: … has no \\`filesystem\\``, `… has invalid \\`filesystem\\``, `… EL10 leaf … must set \\`filesystem\\` to 'xfs'`, or `… non-EL leaf … must not set \\`filesystem\\` to 'xfs'`, then `TUNAOS_INSTALLER_CATALOG_FAIL` ([#5887](https://github.com/tuna-os/tunaOS/issues/5887))"
area: "installer"
---

# A build stops in `90-image-info.sh` with …

**Symptom:** A build stops in `90-image-info.sh` with `ERROR: verify-installer-catalog: … has no \`filesystem\``, `… has invalid \`filesystem\``, `… EL10 leaf … must set \`filesystem\` to 'xfs'`, or `… non-EL leaf … must not set \`filesystem\` to 'xfs'`, then `TUNAOS_INSTALLER_CATALOG_FAIL` ([#5887](https://github.com/tuna-os/tunaOS/issues/5887))

**Measured cause:** The installer falls back to `btrfs` when a catalog leaf names no `filesystem` ([tuna-os/installer#542](https://github.com/tuna-os/installer/issues/542)), so an omitted `filesystem` would install EL10 onto `btrfs`, while non-EL bases require `btrfs` (or `ext4` on composefs cells without the btrfs fs-verity fix). `build_scripts/checks/verify-installer-catalog.sh` fails when a leaf omits `filesystem`, names an unsupported filesystem, sets a non-`xfs` filesystem on EL10, or sets `xfs` on a non-EL base.

**Fix:** `build_scripts/90-image-info.sh` resolves `filesystem` via `cell_filesystem()` in `scripts/lib/installer_medium.py` (using `tunaos.toml` and `installer-medium/evidence/images.json`, or `IS_*` / `BASE_IMAGE` EL10 detection when `tunaos.toml` is absent). Fix whatever overwrote `/etc/bootc-installer/images.json`, or fix the stale `[[installer_medium.cells]]` declaration / `IS_*` / `BASE_IMAGE` input. Test: `tests/regressions/test_issue_5887_catalog_leaf_filesystem.py`.
