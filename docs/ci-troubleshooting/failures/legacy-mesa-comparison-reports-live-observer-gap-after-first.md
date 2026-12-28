---
symptom: "Mesa comparison reports `live-observer-gap-after-first-observation` with `loginctl: Failed to get path for session '50': No session '50' known`"
area: "mesa"
---

# Mesa comparison reports `live-observer-gap-after-first-observation` with …

**Symptom:** Mesa comparison reports `live-observer-gap-after-first-observation` with `loginctl: Failed to get path for session '50': No session '50' known`

**Measured cause:** [Run41234225393](https://github.com/tuna-os/tunaOS/actions/runs/41234225393), exact head `02f2746c217c8f15683f709e2a962625f5c2b5fc`: a short-lived logind session exited between `list-sessions` and `show-session`. Both arms retained this error; neither teardown barrier timed out.

**Fix:** Skip that stale ID only when `show-session` exits 1 with the exact missing-ID error and a new, successful `list-sessions` proves the same ID is absent. A still-listed ID, permission failure, bus failure or failed recheck remains an observation failure. Do not retry the guest, hide real observer gaps or change probe verdicts.
