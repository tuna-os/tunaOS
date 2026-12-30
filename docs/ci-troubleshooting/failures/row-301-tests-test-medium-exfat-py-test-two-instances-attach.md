---
symptom: "`tests/test_medium_exfat.py::test_two_instances_attach_the_medium_once` still fails on the CI runner after row 297, `assert 2 == 1` in `ventoy-mapping` and `two-copies` (PR #6318, run 51948745042)"
area: "workflow"
legacy_row: 301
---

# `tests/test_medium_exfat.py::test_two_instances_attach_the_medium_once` still fails on …

**Symptom:** `tests/test_medium_exfat.py::test_two_instances_attach_the_medium_once` still fails on the CI runner after row 297, `assert 2 == 1` in `ventoy-mapping` and `two-copies` (PR #6318, run 51948745042)

**Measured cause:** `medium-exfat.sh` used `mkdir` without `-p` as its lock. uutils `mkdir` 0.7.0 and 0.8.0 return success when the create fails but the directory exists, so two instances hold the lock. Measured with `uu_mkdir` 0.8.0: two concurrent calls both succeeded in 1031 of 3000 tries, GNU `mkdir` in 0. That the runner ran uutils is inferred.

**Fix:** The lock is a noclobber redirection, `(set -C && : >"$run/lock")`, which the shell creates with `O_EXCL`. The initrd gets `rm` in place of `rmdir`. Test: `test_the_lock_holds_where_mkdir_accepts_an_existing_directory`. Do not use `mkdir` as a lock.
