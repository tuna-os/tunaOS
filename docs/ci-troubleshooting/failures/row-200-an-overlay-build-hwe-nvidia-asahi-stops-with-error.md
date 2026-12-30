---
symptom: "An overlay build (`-hwe`, `-nvidia`, `-asahi`) stops with `ERROR: akmods-nvidia-open-<stream> has no digest in registry-map.yaml`, or its first `FROM` fails with `manifest unknown` for `ublue-os/akmods-nvidia-open@sha256:...` ([#4697](https://github.com/tuna-os/tunaOS/issues/4697))"
area: "nvidia"
legacy_row: 200
---

# An overlay build (`-hwe`, `-nvidia`, `-asahi`) stops with …

**Symptom:** An overlay build (`-hwe`, `-nvidia`, `-asahi`) stops with `ERROR: akmods-nvidia-open-<stream> has no digest in registry-map.yaml`, or its first `FROM` fails with `manifest unknown` for `ublue-os/akmods-nvidia-open@sha256:...` ([#4697](https://github.com/tuna-os/tunaOS/issues/4697))

**Measured cause:** The akmods image is pinned by digest per stream. In the first case `COREOS_STABLE_VERSION` moved to a stream with no entry. In the second, the registry no longer serves the pinned digest, usually because a Renovate bump waits for review.

**Fix:** Read the current digest of the stream's tag from ghcr.io (the index digest, which covers amd64 and arm64) and put it in the `akmods-nvidia-open-<stream>` entry of `registry-map.yaml`, or merge the open Renovate PR. Do not go back to the tag: the kernel is installed with `--nosignature`, and the digest is the only check on it. Test: `tests/regressions/test_issue_4697_containerfile_inputs_are_pinned.py`.
