---
symptom: "Resolve cells fails with exit code 137 in Set up runner"
area: "ci"
---

# Resolve cells fails with exit code 137 before any step

**Symptom:** Resolve cells fails with exit code 137 in Set up runner. It happens in `Image installer` on a push or a schedule, the annotation is `Process completed with exit code 137`, and no cell runs.

**Cause:** the job log of run 52868262467 names the machine: `t3.nano`, `InstanceRAM 412.18 MiB`. The shared `small-amd64` pool of tuna-os/ci set no RAM minimum. The RunsOn hook `/runs-on/pre.sh` was killed for memory.

**Fix:** tuna-os/ci#246 gave the shared pool at least 4 GB. Keep no pool of that name in `.github/runs-on.yml`: it would replace the shared one as a whole ([RunsOn configuration](https://runs-on.com/configuration/repo-config)) (#6533; `tests/regressions/test_issue_6533_resolve_runner_has_memory.py`).
