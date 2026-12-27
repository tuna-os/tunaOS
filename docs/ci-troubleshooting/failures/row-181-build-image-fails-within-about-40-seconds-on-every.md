---
symptom: "`Build Image` fails within about 40 seconds on every variant on main after #5867 (run 50590332186, `wolffish:base`)"
area: "build"
legacy_row: 181
---

# `Build Image` fails within about 40 seconds on every variant on main after #5867 (run …

**Symptom:** `Build Image` fails within about 40 seconds on every variant on main after #5867 (run 50590332186, `wolffish:base`)

**Measured cause:** `4bfd346` added the published image (`<image>:<tag>`) as a second `--cache-from` in the `Configure buildah registry layer cache` step. buildah takes a bare cache repository for `--cache-from` and `--cache-to` and rejects a tag or digest ("repository must contain neither a tag nor digest"). The cause is inferred from the comment in the workflow and from buildah's documented bare-repository rule for `--cache-from`/`--cache-to`. It is not reproduced, because the worker has no buildah or podman.

**Fix:** The second `--cache-from` is removed; only `--cache-from ${CACHE_REPO}` remains. `tests/regressions/test_issue_5815_buildah_cache_refs_are_untagged.py` asserts that every cache operand has no tag or digest.
