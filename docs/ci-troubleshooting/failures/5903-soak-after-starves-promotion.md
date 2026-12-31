---
symptom: "HOLD marlin:tuna Soak-After: <sha> asks 7d, eligible <date> (the date moves forward every day)"
area: "ci"
---

# `:stable` stays on an old image while the cell publishes daily (Soak-After)

**Symptom.** `HOLD marlin:tuna Soak-After: <sha> asks 7d, eligible <date> (the date moves forward every day)`. A bare tag does not move for more than a week, although new
`:testing` images arrive daily. Every `promote-stable.yml` run says
`HOLD ... Soak-After: <sha> asks 7d, eligible <date>`, and the date moves forward
each day. Measured on 2026-12-31: `marlin:tuna` was the same digest as
`tuna-20261219`, without the tuna-desktop beta.4 pin from f90e469ab (#5903).

**Cause.** `scripts/promote-stable.py` gated only the newest generation that had
served `soak_days` (3). Its range from stable held a `Soak-After: 7d` commit, and
the next day a newer 4-day-old candidate replaced it. Stable never moved, so the
trailer never left the range.

**Fix.** When only Soak-After holds the newest soaked candidate, the script takes
the newest older generation that moves stable forward and has served the
trailers of its own range. A failed read of an older generation ends the search
and holds the cell, so it cannot select a still older image. See
[PIPELINE.md](../../PIPELINE.md#stable-promotion) and
`tests/regressions/test_issue_5903_soak_after_starvation.py`.
