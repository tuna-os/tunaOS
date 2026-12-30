---
symptom: "Local `just build <variant> <flavor>` dies at Pass 3 with `writing blob to file \"/tmp/container_images_storage.../35\": no space left on device`, after the image itself built fine"
area: "build"
legacy_row: 23
---

# Local `just build <variant> <flavor>` dies at Pass 3 with …

**Symptom:** Local `just build <variant> <flavor>` dies at Pass 3 with `writing blob to file "/tmp/container_images_storage.../35": no space left on device`, after the image itself built fine

**Root cause:** Not a repo bug — a workstation one. `scripts/build-image-inner.sh` honours `TMPDIR` for both the chunkah scratch dir and `podman load`, and on an atomic desktop (Bluefin here) `/tmp` is a 7.7 GB RAM-backed tmpfs, which a ~4 GB rechunked OCI archive plus podman's staging copy overruns. CI runners have a disk-backed `/tmp`, which is why this never appears there

**Fix:** Build with a disk-backed scratch: `TMPDIR=/var/tmp/tunaos-build just build ...`. Note the failing step runs `podman system prune -af` just before it, so a failure here costs the whole build cache — set `TMPDIR` on the first attempt, not the second
