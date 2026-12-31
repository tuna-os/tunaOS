---
symptom: "A build stops in `90-image-info.sh` with `ERROR: verify-installer-catalog: … lists images outside ghcr.io/tuna-os/` or `… has no non-empty images list`, then `TUNAOS_INSTALLER_CATALOG_FAIL` ([#4858](https://github.com/tuna-os/tunaOS/issues/4858))"
area: "installer"
---

# A build stops in `90-image-info.sh` with …

**Symptom:** A build stops in `90-image-info.sh` with `ERROR: verify-installer-catalog: … lists images outside ghcr.io/tuna-os/` or `… has no non-empty images list`, then `TUNAOS_INSTALLER_CATALOG_FAIL` ([#4858](https://github.com/tuna-os/tunaOS/issues/4858))

**Measured cause:** Each installer frontend reads `/etc/bootc-installer/images.json` first. Without that file, it lists the catalog bundled from fisherman. The Bonito Installer then offered "Aurora > Aurora DX > Fedora 43" (`ghcr.io/ublue-os/aurora-dx:43`). The check found a catalog that is missing or empty, or that names an image outside the namespace of the recipe's `imgref`.

**Fix:** `90-image-info.sh` writes the catalog with this image only. Find what changed the file after it ran, or what removed the writer. Reach other images with a custom image reference, not the default catalog. Test: `tests/regressions/test_issue_4858_installer_lists_only_tunaos_images.py`.
