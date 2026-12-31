---
symptom: "Fork PR simulation fails `just-fix.yml` for `same-repo-contributor` and `renovate` again after the #5574 fix; the external persona passes (run 49469782385, [#5774](https://github.com/tuna-os/tunaOS/issues/5774))"
area: "fork"
---

# Fork PR simulation fails `just-fix.yml` for `same-repo-contributor` and `renovate` again …

**Symptom:** Fork PR simulation fails `just-fix.yml` for `same-repo-contributor` and `renovate` again after the #5574 fix; the external persona passes (run 49469782385, [#5774](https://github.com/tuna-os/tunaOS/issues/5774))

**Measured cause:** Unmeasured: the run log was not readable from the worker (no forge credentials). The simulation deleted each persona's job summary before anyone could read the drift it reported.

**Fix:** `scripts/run-fork-simulation.sh` now prints the job summary of a failing persona before cleanup. The next scheduled run names the drifting files. Root-cause fix still open.
