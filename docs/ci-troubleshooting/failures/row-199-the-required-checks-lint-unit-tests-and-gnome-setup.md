---
symptom: "The required checks `Lint`, `Unit Tests` and `gnome-setup series builds` of a pull request stay `expected` and never report, while its Pipelines-as-Code checks finish (PR #5996, head `3460476fe`)"
area: "desktop"
legacy_row: 199
---

# The required checks `Lint`, `Unit Tests` and `gnome-setup series builds` of a pull …

**Symptom:** The required checks `Lint`, `Unit Tests` and `gnome-setup series builds` of a pull request stay `expected` and never report, while its Pipelines-as-Code checks finish (PR #5996, head `3460476fe`)

**Measured cause:** The pull request conflicts with main. GitHub does not start `pull_request` workflows on a conflicted pull request, and all three checks come from `.github/workflows/pr.yml`. Here `renovate.json` and `tunaos.toml` conflicted after #6072.

**Fix:** Merge main into the branch and resolve the conflicts. The commit must have main as its second parent: to copy main's files into an ordinary commit does not clear the conflict (`529330fff` has one parent, so the merge base stayed at `7a0b18661` and the checks still did not report). To check: `git merge-base --is-ancestor <main sha> HEAD`. Do not change the ruleset or rename the checks. For `target_observation_sha256` in `tunaos.toml`, neither side is correct for the merged tree: run `python3 scripts/refresh-package-observation.py --catalog debian-trixie --write` after the last edit. To find the conflicts first: `git merge-tree --write-tree HEAD origin/main` names each conflicted file. When the worker cannot record a merge, and a hash of a changed file conflicts, cut the PR to the part that does not touch that file.
