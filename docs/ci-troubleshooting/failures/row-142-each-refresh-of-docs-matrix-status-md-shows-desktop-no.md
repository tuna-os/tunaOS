---
symptom: "Each refresh of `docs/MATRIX-STATUS.md` shows `desktop`, `no_silent_omissions` and `parity` as `digest-mismatch` against the Desktop Contract Sweep or Package Parity of the day before, although a newer sweep run exists. Example: the 2026-12-08 board scored marlin:gnome from sweep 47920923031 (2026-12-07), not from sweep 48148030355 (2026-12-08) ([#5646](https://github.com/tuna-os/tunaOS/issues/5646))"
area: "desktop"
legacy_row: 142
---

# Each refresh of `docs/MATRIX-STATUS.md` shows `desktop`, `no_silent_omissions` and …

**Symptom:** Each refresh of `docs/MATRIX-STATUS.md` shows `desktop`, `no_silent_omissions` and `parity` as `digest-mismatch` against the Desktop Contract Sweep or Package Parity of the day before, although a newer sweep run exists. Example: the 2026-12-08 board scored marlin:gnome from sweep 47920923031 (2026-12-07), not from sweep 48148030355 (2026-12-08) ([#5646](https://github.com/tuna-os/tunaOS/issues/5646))

**Measured cause:** matrix-status ran only on its `0 6` cron. The sweep is `0 8` and parity is `40 8`. GitHub starts all three hours late but in cron order (2026-12-08: matrix-status 48119462994 created 17:32, sweep 48148030355 created 19:56). Thus each board came before the sweeps of the same day.

**Fix:** matrix-status also starts on `workflow_run` when either sweep on main completes, and keeps the 06:00 cron as a backstop. `tests/regressions/test_issue_5646_matrix_status_follows_the_sweeps.py` pins the trigger to the `name:` of the two sweep workflows.
