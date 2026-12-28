---
tags: [docs, ci, troubleshooting]
---

# Write a SYMPTOM/CAUSE/FIX file for anything that cost a debugging cycle

In the same PR as the fix, add one file `docs/ci-troubleshooting/failures/<issue-or-date>-<slug>.md`, with front matter (`symptom`, `area`, optional `fix_commit`), stating the symptom someone would search for, the measured cause and the fix. Add a line to `AGENTS.md` when the lesson generalises. Do not edit `failure-catalog.md` and do not commit an index: two PRs that each add a file then merge without a conflict (#5968). An entry that only says what changed is a changelog entry, not a troubleshooting entry.

Source: `AGENTS.md` PR contract rule 6.
