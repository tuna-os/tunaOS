---
symptom: "the prebuilt bootc does not run on this base"
area: "build"
---

# The sid bootc toolchain needs OpenSSL 4, and Ubuntu 26.04 has OpenSSL 3

**Symptom:** A build of `Containerfile.ubuntu` for `grouper` stops in `build-libostree.sh`: the prebuilt bootc does not run on this base. `/output/usr/bin/bootc: error while loading shared libraries: libssl.so.4` (run 52776629724, all three attempts). A build with a warm registry cache still passes (run 52582289723), because it does not pull the toolchain again.

**Measured cause:** `build-toolchain.yml` publishes to the same `v1.16.11-<arch>` tag on each push that changes `image-versions.yaml`. Debian sid moved to OpenSSL 4 (`libssl4` 4.0.4-2 in the build log), so the push of 2026-12-29 (run 52419038970) links `libssl.so.4`. The version did not change, but the bytes did.

**Fix:** `Containerfile.ubuntu` and `snapper/Containerfile` take v1.16.11 by the digest of the 2026-12-26 push (run 52022447430). A new bootc version uses its tag again and stops at the same probe. The lasting fix is a toolchain that is built on an Ubuntu base. It is not made, because it publishes a new artifact.
