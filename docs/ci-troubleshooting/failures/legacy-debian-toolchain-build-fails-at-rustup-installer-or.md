---
symptom: "Debian toolchain build fails at rustup installer or checksum (#3414)"
area: "installer"
---

# Debian toolchain build fails at rustup installer or checksum (#3414)

**Symptom:** Debian toolchain build fails at rustup installer or checksum (#3414)

**Measured cause:** `toolchain/Containerfile.debian` downloads `rustup-init` pinned to `RUSTUP_VERSION` and verifies sha256 checksums per architecture (`amd64` / `arm64`). A missing `TARGETARCH` build arg or mismatched checksum fails closed.

**Fix:** Pass `--build-arg TARGETARCH=<arch>` during `podman build` (automated in `build-toolchain.yml`), and update `RUSTUP_VERSION` and `RUSTUP_SHA256` in lockstep.
