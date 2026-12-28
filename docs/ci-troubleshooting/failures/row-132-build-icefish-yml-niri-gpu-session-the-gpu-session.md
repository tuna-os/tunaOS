---
symptom: "`build-icefish.yml`, `niri (GPU session)`: the GPU session test passes, then the push fails with `Error: loading trust policy: config file not found: no policy.json file found` right after `Login Succeeded!`. The other Icefish tags push and sign in the same run (run 47248960879)"
area: "signing"
legacy_row: 132
---

# `build-icefish.yml`, `niri (GPU session)`: the GPU session test passes, then the push …

**Symptom:** `build-icefish.yml`, `niri (GPU session)`: the GPU session test passes, then the push fails with `Error: loading trust policy: config file not found: no policy.json file found` right after `Login Succeeded!`. The other Icefish tags push and sign in the same run (run 47248960879)

**Measured cause:** The job runs in a `nixos/nix` container, which has no `/etc/containers/policy.json`; skopeo refuses to copy without a trust policy. The hosted jobs' runners ship one

**Fix:** `icefish/ci/niri-gpu.sh` writes an accept-anything policy when none exists, before `skopeo copy`. The pushed digest is signed with cosign in the same step (#5444)
