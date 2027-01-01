---
symptom: "Fork PR simulation (`.github/workflows/fork-simulation.yml`) fails `just-fix.yml` for `same-repo-contributor` and `renovate`; the `just-fix` summary lists `uses: $/` to `uses: ./` diffs across workflows and actions (run 47928623278, [#5574](https://github.com/tuna-os/tunaOS/issues/5574))"
area: "fork"
---

# Fork PR simulation (`.github/workflows/fork-simulation.yml`) fails `just-fix.yml` for …

**Symptom:** Fork PR simulation (`.github/workflows/fork-simulation.yml`) fails `just-fix.yml` for `same-repo-contributor` and `renovate`; the `just-fix` summary lists `uses: $/` to `uses: ./` diffs across workflows and actions (run 47928623278, [#5574](https://github.com/tuna-os/tunaOS/issues/5574))

**Measured cause:** `scripts/run-fork-simulation.sh` rewrote `uses: $/` to `./` in the throwaway clone and only staged `.github/workflows/${workflow}`. `act` copies the dirty working tree into the container, so `just-fix.yml` saw unstaged rewrites in `git status --porcelain`.

**Fix:** `scripts/run-fork-simulation.sh` commits the `.github/workflows` and `.github/actions` rewrites before branching the synthetic PR head, leaving a clean working tree and a single-workflow PR diff. Test: `tests/regressions/test_issue_5574_fork_simulation_clean_tree.py`.
