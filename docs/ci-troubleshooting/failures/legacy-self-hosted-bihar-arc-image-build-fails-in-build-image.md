---
symptom: "Self-hosted (bihar ARC) image build fails in `Build Image` with `Error: failed pushing cache to ghcr.io/tuna-os/tunaos-buildcache: ... invalid status code from registry 403 (Forbidden)`, repeated on all 3 build attempts, although `Login to Podman (sudo)` printed `Login Succeeded!` (yellowfin kde dispatch run 50360650503)"
area: "desktop"
---

# Self-hosted (bihar ARC) image build fails in `Build Image` with …

**Symptom:** Self-hosted (bihar ARC) image build fails in `Build Image` with `Error: failed pushing cache to ghcr.io/tuna-os/tunaos-buildcache: ... invalid status code from registry 403 (Forbidden)`, repeated on all 3 build attempts, although `Login to Podman (sudo)` printed `Login Succeeded!` (yellowfin kde dispatch run 50360650503)

**Measured cause:** A failed `--cache-to` push failed the whole build, so the layer cache gated publishing. Why the push was refused on that runner is not proven; the suspect is that sudo buildah does not read the auth file that sudo podman login wrote

**Fix:** `scripts/build-image-inner.sh` treats the cache push as best-effort: on `failed pushing cache` it drops `--cache-to`, keeps `--cache-from`, and retries once without using a transient-retry attempt. Tests: `tests/bats/test_build_image_retry.bats`. The refused push on bihar is still open
