---
symptom: "`verify-asahi-image.sh` reports `apple DTB dir missing/sparse (0)` on an Arch Aurora image that has 141 device trees ([#6090](https://github.com/tuna-os/tunaOS/issues/6090), arm64 container, 2026-12-25)"
area: "general"
legacy_row: 276
---

# `verify-asahi-image.sh` reports `apple DTB dir missing/sparse (0)` on an Arch Aurora …

**Symptom:** `verify-asahi-image.sh` reports `apple DTB dir missing/sparse (0)` on an Arch Aurora image that has 141 device trees ([#6090](https://github.com/tuna-os/tunaOS/issues/6090), arm64 container, 2026-12-25)

**Measured cause:** `linux-aurora` installs the trees flat in `/usr/lib/modules/<kver>/dtbs/`, not in a `dtbs/apple/` directory.

**Fix:** `build_scripts/overlay/asahi.sh` copies them to `dtb/apple/`.
