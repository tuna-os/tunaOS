---
symptom: "Promote Stable prints 'lifecycle pass' with a run that is weeks old"
area: "ci"
---

# Promote Stable prints 'lifecycle pass' with a run that is weeks old

**Cause.** `bootc-lifecycle.yml` was disabled on 2026-10-15. The promoter takes
the newest completed scheduled run and did not look at its age. Promote Stable
run 50812727994 (2026-12-21) passed 50 cells on run 38713238238, which was 67
days old and had tested other images (#5963).

**Fix.** `scripts/promote-stable.py` reads `freshness_sla_days` from
`.github/green-criteria.yml`: 8 days for the lifecycle run and 2 days for the
desktop contract sweep. Older evidence prints `stale (run, date, age, limit)` and
holds the cell. If every cell is stale, look for a disabled or failing schedule:
`gh api repos/tuna-os/tunaOS/actions/workflows/bootc-lifecycle.yml --jq .state`.
