---
symptom: "Resolve cells fails with exit code 137 in Set up runner"
area: "ci"
---

# Resolve cells fails with exit code 137 before any step

**Symptom:** Resolve cells fails with exit code 137 in Set up runner. `Image installer` on a push or a schedule ends in `Resolve cells`. The step is `Set up runner`, the annotation is `Process completed with exit code 137`, and no cell runs.

**Cause:** the job log of run 52868262467 names the machine: `t3.nano`, `InstanceRAM 412.18 MiB`. The shared `small-amd64` pool of tuna-os/ci set no RAM minimum. The RunsOn hook `/runs-on/pre.sh` was killed for memory. Dispatch runs passed because they use `ubuntu-latest` unless `runner=runs-on`.

**Fix:** `.github/runs-on.yml` defines its own `small-amd64` pool with at least 4 GB. A repository pool replaces the shared one as a whole ([RunsOn configuration](https://runs-on.com/configuration/repo-config)). RunsOn reads this file from the default branch of a public repository, so a pull request cannot test a change to it (#6533; `tests/regressions/test_issue_6533_resolve_runner_has_memory.py`).
