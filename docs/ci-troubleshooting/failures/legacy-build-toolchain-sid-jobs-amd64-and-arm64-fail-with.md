---
symptom: "`build-toolchain` sid jobs (amd64 and arm64) fail with exit code 100 in the apt install; trixie passes (push run 50513609352, dispatch run 50515644088, [#4843](https://github.com/tuna-os/tunaOS/issues/4843))"
area: "build"
---

# `build-toolchain` sid jobs (amd64 and arm64) fail with exit code 100 in the apt install …

**Symptom:** `build-toolchain` sid jobs (amd64 and arm64) fail with exit code 100 in the apt install; trixie passes (push run 50513609352, dispatch run 50515644088, [#4843](https://github.com/tuna-os/tunaOS/issues/4843))

**Measured cause:** sid renamed `libselinux1-dev` to `libselinux-dev` 3.12-1, and the leftover `libselinux1-dev` 3.9-2 needs `libselinux1 (= 3.9-2)`, which sid no longer has. #5873 was the first change to name it explicitly, and no PR built sid because the workflow ran only on push to main or dispatch.

**Fix:** Install `libselinux-dev` (trixie resolves it to `libselinux1-dev`) in the one build-deps apt pass of `toolchain/Containerfile.debian`, and build all four cells on `pull_request` (push steps skipped). The sid `libostree-dev` install runs with `-o Debug::pkgProblemResolver=yes` so a failure prints its reason. Test: `tests/regressions/test_issue_4843_toolchain_single_apt_pass.py`.
