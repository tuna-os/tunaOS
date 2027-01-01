---
symptom: "`tunaos-branding-contract.service` fails with `TUNAOS_BRANDING_FAIL ... failed=desktop.niri.greeter` (`verify-dms-greeter exited 0`) even though `verify-dms-greeter` printed `TUNAOS_DMS_GREETER_SKIP` and exited 0 (run 48900317732, [#5394](https://github.com/tuna-os/tunaOS/issues/5394))"
area: "desktop"
legacy_row: 186
---

# `tunaos-branding-contract.service` fails with …

**Symptom:** `tunaos-branding-contract.service` fails with `TUNAOS_BRANDING_FAIL ... failed=desktop.niri.greeter` (`verify-dms-greeter exited 0`) even though `verify-dms-greeter` printed `TUNAOS_DMS_GREETER_SKIP` and exited 0 (run 48900317732, [#5394](https://github.com/tuna-os/tunaOS/issues/5394))

**Root cause:** `companion()` in `build_scripts/checks/verify-branding.sh` matched only `_OK` and `_FAIL` markers, so a `_SKIP` line left the match empty and fell through to `fail`.

**Fix:** `companion()` records `*_SKIP` on exit 0 as `skip`. Guarded by `tests/bats/test_branding_runtime.bats` and `tests/regressions/test_issue_5394_installer_grid_fixes.py`.
