---
symptom: "Build stops at the rechunk step with `ERROR: cannot pull the pinned chunkah image quay.io/coreos/chunkah@sha256:...`, after podman's own pull error"
area: "build"
---

# Build stops at the rechunk step with …

**Symptom:** Build stops at the rechunk step with `ERROR: cannot pull the pinned chunkah image quay.io/coreos/chunkah@sha256:...`, after podman's own pull error

**Measured cause:** The `coreos-chunkah` digest in `registry-map.yaml` no longer resolves (upstream garbage-collected it, as in tunaOS#1568) or the registry is unreachable. `scripts/build-image-inner.sh` used to hide the pull error and build chunkah from the default branch of `coreos/chunkah` instead, so a release image was rechunked by unpinned upstream code.

**Fix:** Refresh the digest in `registry-map.yaml` (Renovate proposes it) or retry when the registry is back. For a local build only, `CHUNKAH_BUILD_FROM_SOURCE=1` runs `scripts/build-chunkah.sh`.

**Test:** `tests/bats/test_chunkah_rechunk.bats`
