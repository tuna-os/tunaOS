---
symptom: "lifecycle: n/a (cell not in run"
area: "release"
---

# Promote Stable reports "lifecycle pass" for a cell that no job tested (#6043)

**Symptom.** `scripts/promote-stable.py evaluate` prints `lifecycle pass` or
`lifecycle: n/a (cell not in run N)` for a cell whose `bootc-lifecycle.yml`
job was cancelled or skipped, or that has no job for one architecture.

**Cause.** `lifecycle_gate` held a cell only for `failure` and `timed_out`,
and read the expected architectures from the run itself. `lifecycle_gate`
called with `amd64 cancelled, arm64 skipped`, and with no `arm64` job,
returned a pass in both cases.

**Fix.** `lifecycle_arches` states which jobs the workflow must have run, and
only `success` passes. `tests/test_promote_stable.py` runs the workflow's jq
program and fails when the two rules differ. A cell added after the last
scheduled run holds (`not in run N yet`) until the next run.
