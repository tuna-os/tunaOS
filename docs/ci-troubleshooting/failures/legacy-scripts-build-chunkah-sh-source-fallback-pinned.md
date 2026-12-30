---
symptom: "`scripts/build-chunkah.sh` source fallback (pinned `chunkah` image pull failed) dies with `invalid options \"rw, shared, rw, bind\", can only specify 1 'rw' or 'ro' option` (exit 125) at `RUN --mount=type=cache,rw,id=dnf,...` ([#3809](https://github.com/tuna-os/tunaOS/issues/3809))"
area: "build"
---

# `scripts/build-chunkah.sh` source fallback (pinned `chunkah` image pull failed) dies with …

**Symptom:** `scripts/build-chunkah.sh` source fallback (pinned `chunkah` image pull failed) dies with `invalid options "rw, shared, rw, bind", can only specify 1 'rw' or 'ro' option` (exit 125) at `RUN --mount=type=cache,rw,id=dnf,...` ([#3809](https://github.com/tuna-os/tunaOS/issues/3809))

**Measured cause:** Podman 4.9.3 / Buildah 1.33.7 (Ubuntu 24.04 runners) already add an implicit `rw` to every cache mount, then append the explicit one from upstream `coreos/chunkah`'s Containerfile (`type=cache,rw,...` on 3 RUN lines). Reproduced locally with podman 4.9.3 on a 3-line Containerfile; dropping `rw` from the cache mount makes the parse succeed

**Fix:** The script now builds from a temp copy of the Containerfile with `rw` stripped from `--mount=type=cache` options only; bind mounts (`type=bind,...,rw`, read-only without it) are untouched and the checked-out source is never modified. Cache mounts are writable by default on every Podman/Buildah, so newer versions are unaffected. Covered by `tests/bats/test_build_chunkah.bats`

**Test:** `tests/bats/test_build_chunkah.bats`
