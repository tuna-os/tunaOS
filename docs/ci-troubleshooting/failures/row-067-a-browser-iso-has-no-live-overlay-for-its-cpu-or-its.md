---
symptom: "A browser ISO has no live overlay for its CPU, or its installer version differs from the release"
area: "installer"
legacy_row: 67
---

# A browser ISO has no live overlay for its CPU, or its installer version differs from the …

**Symptom:** A browser ISO has no live overlay for its CPU, or its installer version differs from the release

**Root cause:** The workflow made one overlay for each flavor. Its tag and data did not name the CPU. The source check read four old desktop repos and allowed old Fisherman commits.

**Fix:** Build `amd64` and `arm64` overlays on native runners. Publish one multi-platform tag for each flavor. Record the base digest, platform, app, Flatpak commit, and bundle digest. Check all five `bootc-installer:prod` sources at Fisherman `d349c31e` or newer.
