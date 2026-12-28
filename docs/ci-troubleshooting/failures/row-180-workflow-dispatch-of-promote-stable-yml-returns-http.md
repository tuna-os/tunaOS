---
symptom: "`workflow_dispatch` of `promote-stable.yml` returns HTTP 422 `failed to parse workflow: Invalid dependency lockfile ... references actions not present in the lockfile` ([#5351](https://github.com/tuna-os/tunaOS/issues/5351))"
area: "workflow"
legacy_row: 180
---

# `workflow_dispatch` of `promote-stable.yml` returns HTTP 422 …

**Symptom:** `workflow_dispatch` of `promote-stable.yml` returns HTTP 422 `failed to parse workflow: Invalid dependency lockfile ... references actions not present in the lockfile` ([#5351](https://github.com/tuna-os/tunaOS/issues/5351))

**Measured cause:** #5872 (2a8107080) replaced the tag refs in `promote-stable.yml` with raw commit SHAs, while `.github/workflows/actions.lock` locks that workflow's tags (`actions/checkout@v7.0.1`, `upload-artifact@v7.0.2`, `download-artifact@v8.0.2`). `check-action-pins.py` accepted any 40-hex ref, so the gate passed.

**Fix:** Use the locked tag refs in the workflow. `check-action-pins.py` now fails a SHA ref that the workflow's lock entry does not list (workflows with no entry, and cross-repository reusable workflow calls, may still use SHAs). Test: `tests/test_the_action_pin_gate_rejects_mutable_refs.py`.
