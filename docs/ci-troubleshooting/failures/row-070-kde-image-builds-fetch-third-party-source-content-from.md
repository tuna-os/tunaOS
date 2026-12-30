---
symptom: "KDE image builds fetch third-party source content from mutable references as root during image build (tunaOS#3391)"
area: "desktop"
legacy_row: 70
---

# KDE image builds fetch third-party source content from mutable references as root during …

**Symptom:** KDE image builds fetch third-party source content from mutable references as root during image build (tunaOS#3391)

**Root cause:** `build_scripts/desktop/kcm-ublue.sh` cloned `ledif/kcm_ublue` via `git clone --branch` using the mutable release tag from `image-versions.yaml`, and downloaded Oversteer udev rules directly from upstream `berarma/oversteer`'s mutable `master` branch

**Fix:** Pinned `kcm_ublue` and `oversteer_udev` to immutable full 40-character commit SHAs in `image-versions.yaml`, added validation before download/build, switched `kcm_ublue` to commit-archive extraction, fetched Oversteer rules by commit SHA, and added Renovate `git-refs` regex manager. Regression test: `tests/regressions/test_issue_3391_kde_sources_are_pinned.py`
