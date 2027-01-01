---
symptom: "GNOME Settings > Apps lists no app on `marlin:tuna` or `marlin:gnome`, so no per-app permission page opens ([#6122](https://github.com/tuna-os/tunaOS/issues/6122), VM run of 2026-10-30)"
area: "desktop"
legacy_row: 264
---

# GNOME Settings > Apps lists no app on `marlin:tuna` or `marlin:gnome`, so no per-app …

**Symptom:** GNOME Settings > Apps lists no app on `marlin:tuna` or `marlin:gnome`, so no per-app permission page opens ([#6122](https://github.com/tuna-os/tunaOS/issues/6122), VM run of 2026-10-30)

**Measured cause:** Arch builds `gnome-control-center` with `libmalcontent` and leaves `malcontent` as an optional dependency. `marlin:tuna-20261031` and `marlin:gnome-20261105` have no `malcontent` in the pacman database. Later images got it only as a dependency of `gnome-initial-setup`. The first dated tags with `malcontent` 0.14.0-4 are `tuna-20261101` (amd64 `sha256:9e54fcb802365ded1311e51bef7f93af576fa888ed8dbbcc0e5d5a2982e0d5c2`) and `gnome-20261106` (amd64 `sha256:9b6492c2ad05b4223e451d4cc59a6281a6b401482e1effd5def8c14d719e4544`). That the Apps page lists apps on them is unproven: no VM run has checked it.

**Fix:** The pacman lists in `tunaos.toml` name `malcontent`, so the build stops when it cannot be installed. Check an image with `podman run --rm <image> pacman -Q malcontent`. Test: `tests/regressions/test_issue_6122_marlin_names_malcontent.py`.
