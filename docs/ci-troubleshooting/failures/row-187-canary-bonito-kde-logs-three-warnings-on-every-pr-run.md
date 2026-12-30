---
symptom: "`canary bonito:kde` logs three warnings on every PR run: `build deps unavailable in the active repos: gcc-g++ kf6-config-devel ...`, `Failed to lookup RuntimeDirectory path: No such device or address` / `systemd-analyze verify reported unit problems (desktop=kde)`, and `No files were found with the provided path: verify-out/serial.log` (runs 150876188622, 151015341066, [#5587](https://github.com/tuna-os/tunaOS/issues/5587))"
area: "desktop"
legacy_row: 187
---

# `canary bonito:kde` logs three warnings on every PR run …

**Symptom:** `canary bonito:kde` logs three warnings on every PR run: `build deps unavailable in the active repos: gcc-g++ kf6-config-devel ...`, `Failed to lookup RuntimeDirectory path: No such device or address` / `systemd-analyze verify reported unit problems (desktop=kde)`, and `No files were found with the provided path: verify-out/serial.log` (runs 150876188622, 151015341066, [#5587](https://github.com/tuna-os/tunaOS/issues/5587))

**Root cause:** Three shared defects. (1) `build_scripts/desktop/kcm-ublue.sh` listed `gcc-g++` and unprefixed `kf6-*` names (`kf6-config-devel`, `kf6-i18n-devel`, ...); Fedora and EPEL10 name them `gcc-c++` and `kf6-k*` (`kf6-kconfig-devel`, `kf6-ki18n-devel`, ...). (2) `build_scripts/checks/verify-desktop-experience.sh` ran `systemd-analyze verify --user` without `XDG_RUNTIME_DIR` inside container builds and without `--man=no` or `--recursive-errors=no` gating. (3) `Upload PR verification evidence` in `.github/workflows/reusable-build-image.yml` ran with `if: always()` even when `Boot-verify image (PR gate)` did not run or wrote no files

**Fix:** `kcm-ublue.sh` uses `gcc-c++` and `kf6-k*-devel` names. `verify-desktop-experience.sh` creates a temporary `XDG_RUNTIME_DIR` when unset, gates on `--man=no --recursive-errors=no`, and keeps `--recursive-errors=yes` informational. `reusable-build-image.yml` gates `Normalize` and `Upload PR verification evidence` on `steps.pr_boot_verify.outcome` and `has_files == 'true'`. Test: `tests/regressions/test_issue_5587_canary_bonito_kde_checks.py`
