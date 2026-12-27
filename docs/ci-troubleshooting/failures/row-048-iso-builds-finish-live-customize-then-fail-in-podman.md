---
symptom: "ISO builds finish live-customize, then fail in `podman commit` at exactly 600.0 seconds with exit 124: skipjack:xfce on both rootless and root paths, and marlin:gnome/kde with native `overlay` storage"
area: "installer"
legacy_row: 48
---

# ISO builds finish live-customize, then fail in `podman commit` at exactly 600.0 seconds …

**Symptom:** ISO builds finish live-customize, then fail in `podman commit` at exactly 600.0 seconds with exit 124: skipjack:xfce on both rootless and root paths, and marlin:gnome/kde with native `overlay` storage

**Root cause:** The limit was in Tacklebox, not in the runner or the storage driver. Its post-customize commit ran under a literal `timeout --foreground 600`, so a slow commit of a multi-gigabyte desktop layer and a real wedge gave the same exit 124. Root and faster storage helped some cells, but 600 seconds was not a valid limit for all of them (tunaOS#1893). Tacklebox also ignores a `TBOX_CUSTOMIZE_COMMIT_TIMEOUT` it cannot parse and uses 600, so a typo gives the same failure

**Fix:** Pinned Tacklebox `ae93e9b` (tuna-os/tacklebox#300), which reads `TBOX_CUSTOMIZE_COMMIT_TIMEOUT`. `scripts/lib/tacklebox.sh` sets it to 1800 when the caller does not, stops with exit 2 on a value that is not a whole number, and forwards exported `TBOX_*` settings into the Tacklebox container. The 4800-second `TUNAOS_TACKLEBOX_TIMEOUT_SECONDS` stays the outer limit, so `0` cannot make a build run without end. `tests/regressions/test_issue_1893_customize_commit_deadline.py` runs the real adapter and proves that the value gets to Tacklebox
