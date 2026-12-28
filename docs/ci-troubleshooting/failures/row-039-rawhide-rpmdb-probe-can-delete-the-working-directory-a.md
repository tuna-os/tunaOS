---
symptom: "**`rawhide_rpmdb_probe` can delete the working directory.** A full `bats tests/bats/` run destroyed a checkout of this repo — every user-owned file including `.git`, leaving only a root-owned `.build`. In the same run every test after `test_rawhide_rpmdb_probe.bats` failed with `shell-init: error retrieving current directory: getcwd: cannot access parent directories` (75 failures instead of 11)"
area: "build"
legacy_row: 39
---

# `rawhide_rpmdb_probe` can delete the working directory. A full `bats tests/bats/` run …

**Symptom:** **`rawhide_rpmdb_probe` can delete the working directory.** A full `bats tests/bats/` run destroyed a checkout of this repo — every user-owned file including `.git`, leaving only a root-owned `.build`. In the same run every test after `test_rawhide_rpmdb_probe.bats` failed with `shell-init: error retrieving current directory: getcwd: cannot access parent directories` (75 failures instead of 11)

**Root cause:** `lib.sh`'s copy-up did `_rpmdb_dir="$(readlink -f "$_rpmdb_path")"` — and **`readlink -f ""` does not fail, it returns `$PWD`**. So when `rpm --eval '%_dbpath'` yields nothing (rpm absent, erroring, or stubbed), `_rpmdb_dir` became the working directory, the `-d` guard passed, and the round trip ran `cp -a "$PWD" "$PWD.tbox-copyup"` → `rm -rf "$PWD"` → `mv` back. **The `rm -rf` was not conditional on the `cp -a` succeeding**, so with the disk nearly full the copy failed and the delete ran anyway, with nothing to restore from. Six of the eight tests in `test_rawhide_rpmdb_probe.bats` left `RPM_DBPATH_OUT` unset, so the stub printed an empty string and the suite steered the real function at bats's own cwd — the repo root

**Fix:** Library: refuse a `%_dbpath` that is empty or not absolute **before** resolving it; also require the resolved dir not be `/` or `$PWD`; and make `rm -rf` conditional on the `cp -a` returning success, warning and leaving the directory alone otherwise. The parent-glob cleanup one line down had the same hazard (empty `_rpmdb_dir` → globs against `/`) and is guarded too. Tests: `setup()` now defaults `RPM_DBPATH_OUT` to a real scratch dir so no test can steer the probe at a live cwd, the "nothing to salvage" case is expressed by a new `NO_SALVAGE` stub knob instead of by an empty path, and two new tests run the probe from a scratch cwd with an empty and a relative `%_dbpath` and assert the directory survives. **This also explains 64 of the 75 failures** — they were cascade, not defects
