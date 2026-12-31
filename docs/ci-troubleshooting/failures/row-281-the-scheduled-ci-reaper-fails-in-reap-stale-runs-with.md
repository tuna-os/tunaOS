---
symptom: "The scheduled `CI reaper` fails in `Reap stale runs` with `could not read <repo> actions state in full; nothing was changed: ... (HTTP 5xx)` ([#6236](https://github.com/tuna-os/tunaos/issues/6236))"
area: "general"
legacy_row: 281
---

# The scheduled `CI reaper` fails in `Reap stale runs` with …

**Symptom:** The scheduled `CI reaper` fails in `Reap stale runs` with `could not read <repo> actions state in full; nothing was changed: ... (HTTP 5xx)` ([#6236](https://github.com/tuna-os/tunaos/issues/6236))

**Measured cause:** `gh()` in `scripts/ci-reap-stale.py` sent each read once, so one server error ended the run. Found in the code and reproduced with a stubbed `gh`. Unproven as the cause of [run 51780407212](https://github.com/tuna-os/tunaOS/actions/runs/51780407212): its log was not read

**Fix:** A read that returns HTTP 5xx is tried 3 times. Writes and other errors are not retried. Test: `tests/test_ci_reap_stale.py`
