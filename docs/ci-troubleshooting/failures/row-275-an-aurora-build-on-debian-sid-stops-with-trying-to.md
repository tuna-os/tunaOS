---
symptom: "An Aurora build on Debian sid stops with `trying to overwrite '/usr/share/drirc.d/00-iris-defaults.conf', which is also in package mesa-libgallium` ([#6090](https://github.com/tuna-os/tunaOS/issues/6090), arm64 container, 2026-12-25)"
area: "mesa"
legacy_row: 275
---

# An Aurora build on Debian sid stops with …

**Symptom:** An Aurora build on Debian sid stops with `trying to overwrite '/usr/share/drirc.d/00-iris-defaults.conf', which is also in package mesa-libgallium` ([#6090](https://github.com/tuna-os/tunaOS/issues/6090), arm64 container, 2026-12-25)

**Measured cause:** sid's Mesa 26.3 has that file in `mesa-libgallium`, Aurora's Mesa has it in `libgl1-mesa-dri`, and dpkg unpacks `libgl1-mesa-dri` first.

**Fix:** `build_scripts/asahi/install-aurora-debian.sh` passes `--force-overwrite` for that one transaction.
