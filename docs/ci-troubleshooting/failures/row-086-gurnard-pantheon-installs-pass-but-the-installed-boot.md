---
symptom: "gurnard:pantheon installs pass but the installed boot fails on both legs (run 43640584827): the serial shows `not ok - bootc status succeeds` and nothing else"
area: "boot"
legacy_row: 86
---

# gurnard:pantheon installs pass but the installed boot fails on both legs (run …

**Symptom:** gurnard:pantheon installs pass but the installed boot fails on both legs (run 43640584827): the serial shows `not ok - bootc status succeeds` and nothing else

**Root cause:** `check()` in `e2e-runtime-checks.sh` discarded the failing command's output, and the VM powers off so no journal survives

**Fix:** A failing check prints the first six lines of its output, the mounts of `/`, `/sysroot`, `/var`, `/etc`, and the display manager's journal. `tests/test_a_failed_runtime_check_says_why.py` runs the real `check()` against a failing command.
