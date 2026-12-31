---
symptom: "it is active and has a schedule, but has no scheduled run"
area: "ci"
---

# 6603. A schedule added to an old workflow was reported as overdue

**Symptom.** Issue #6603, `[ci] Attest SBOMs is disabled or overdue`, right
after the schedule was added
([run 52979287054](https://github.com/tuna-os/tunaOS/actions/runs/52979287054)):
it is active and has a schedule, but has no scheduled run

**Cause.** Commit 2948411d8 added a daily 04:40 UTC schedule to
`attest-sbom.yml` and merged after 04:40 on 2026-12-31, so no run was due yet.
`scripts/check-gate-liveness.py` allowed for new workflows by the workflow's
creation date only.

**Fix.** With no scheduled run, the limit now counts from the merge that brought
the `schedule:` trigger to the default branch. The commit date is not enough:
a commit can be much older than its merge.
