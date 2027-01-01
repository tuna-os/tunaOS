---
symptom: "target source observation differs from reviewed pin"
area: "build"
---

# Wiring a per-slot DNF cache into the yellowfin build (#5878)

**Symptom:** `pytest tests/test_package_catalogs.py` fails 38 tests with `target source observation differs from reviewed pin` after a change to `build_scripts/lib.sh` and `scripts/build-image-inner.sh`. The `Test / Primary config` check is red.

**Measured cause:** `config/package-observations/flounder-target-amd64.json` records the sha256 of `build_scripts/lib.sh` and of the primary-build section of `scripts/build-image-inner.sh`. Editing either file changes the observation, and `tunaos.toml` `[package_catalogs.debian-trixie]` pins the observation's own sha256 (`target_observation_sha256`). Refreshing the observation changes its sha256 from `918e01d79592...` (the pin on main) to `0e9ca6a6bdb8...`. Until the pin moves to the new value, the file no longer matches it.

**Fix:** Run `python3 scripts/refresh-package-observation.py --catalog debian-trixie --write` and review the diff. Both the observation and the pin move together. `tests/test_package_catalogs.py` covers it. A shared build script is also pinned for Grouper: run the same command with `--catalog ubuntu-resolute`, and run `tests/test_package_catalog_grouper.py`.

**Yellowfin cache design, for the next reader:** when `CI_DNF_CACHEDIR` is set (self-hosted `tuna-ci-bihar` only) and `VARIANT=yellowfin`, `scripts/build-image-inner.sh` bind-mounts it at `/run/ci-dnf-cache` on the primary build, never under `/var`, because `bootc` cleans `/var` and `build_scripts/99-cleanup.sh` runs `dnf clean all`. Both `build_scripts/lib.sh` and `build_scripts/ci-dnf-bin/dnf` activate only when the cache path is both a directory and an active mountpoint in `/proc/self/mountinfo` (overridable via `TUNAOS_CI_DNF_MOUNTINFO` in tests); `build_scripts/ci-dnf-bin/dnf` adds `--setopt=cachedir=... --setopt=keepcache=1` and passes `clean all` through to the real `dnf`. `CHUNKAH_EXTRA_PRUNE` keeps the mountpoint out of the rechunked archive. `tests/test_yellowfin_bihar_dnf_cache.py` covers the set, unset, and unmounted-directory paths with tool stubs.

**Unproven:** no real `yellowfin` build on `tuna-ci-bihar` with `CI_DNF_CACHEDIR` set has run, so cache reuse and whether `buildah` leaves an empty `/run/ci-dnf-cache` on `SKIP_RECHUNK=1` builds are not measured.
