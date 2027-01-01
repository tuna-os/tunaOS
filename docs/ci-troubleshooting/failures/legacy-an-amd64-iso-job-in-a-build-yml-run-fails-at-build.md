---
symptom: "An amd64 ISO job in a `build-*.yml` run fails at `Build Live ISO`, and the arm64 leg of the same run passes. The log shows `sudo: preserving the entire environment is not supported, '-E' is ignored`, then `Using tacklebox image: ghcr.io/tuna-os/tacklebox:latest`, then `Temporary failure resolving` or `Could not resolve host` in live customize. gurnard:pantheon stopped at `ERROR: polkit unavailable and could not be installed` (Build Gurnard run 46164859591, job 141046998142)"
area: "installer"
---

# An amd64 ISO job in a `build-*.yml` run fails at `Build Live ISO`, and the arm64 leg of …

**Symptom:** An amd64 ISO job in a `build-*.yml` run fails at `Build Live ISO`, and the arm64 leg of the same run passes. The log shows `sudo: preserving the entire environment is not supported, '-E' is ignored`, then `Using tacklebox image: ghcr.io/tuna-os/tacklebox:latest`, then `Temporary failure resolving` or `Could not resolve host` in live customize. gurnard:pantheon stopped at `ERROR: polkit unavailable and could not be installed` (Build Gurnard run 46164859591, job 141046998142)

**Measured cause:** `ubuntu-latest` is Ubuntu 26.04, and its sudo is sudo-rs. sudo-rs ignores `-E` and a bare `--preserve-env`. `reusable-build-artifacts.yml` ran `sudo -E`, so `TACKLEBOX_FROM_SOURCE=1` did not reach `build-iso-tacklebox.sh`. tacklebox ran from its container image, and the live-customize container nested in it got no DNS resolver. The arm64 leg runs on `ubuntu-24.04-arm`, which has classic sudo.

**Fix:** The ISO job names its variables: `sudo --preserve-env=TACKLEBOX_FROM_SOURCE,TBOX_CUSTOMIZE_NETWORK,...` and sets `TBOX_CUSTOMIZE_NETWORK=host`, as `live-iso-bootc.yml` does. The boot gate names `LIVE_MARKER`, `VARIANT`, `FLAVOR` and `PLATFORM`. `tests/regressions/test_issue_4505_iso_job_environment_survives_sudo_rs.py` runs both steps under a fake sudo-rs and fails when a variable is lost.
