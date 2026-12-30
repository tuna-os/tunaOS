---
symptom: "`failure report: a successful build prints nothing extra` (`tests/bats/test_tacklebox_failure_report.bats`) fails now and then in CI, or an ISO build hangs after tacklebox returns at once ([#6263](https://github.com/tuna-os/tunaOS/pull/6263))"
area: "installer"
legacy_row: 284
---

# `failure report: a successful build prints nothing extra` …

**Symptom:** `failure report: a successful build prints nothing extra` (`tests/bats/test_tacklebox_failure_report.bats`) fails now and then in CI, or an ISO build hangs after tacklebox returns at once ([#6263](https://github.com/tuna-os/tunaOS/pull/6263))

**Measured cause:** `tunaos_run_tacklebox_reported` sent `SIGTERM` to its `tail` sentinel. Before the forked child has exec'd `tail`, that runs the caller's `EXIT` trap in the child, and `tail` then survives, so `wait` never returns. Measured with a stubbed runner: 153 of 3000 runs at 48 in parallel ran the trap twice, and one run hung for 10 minutes

**Fix:** The sentinel is stopped with `kill -KILL`. `failure report: a fast runner never runs the caller's trap twice or hangs` covers it
