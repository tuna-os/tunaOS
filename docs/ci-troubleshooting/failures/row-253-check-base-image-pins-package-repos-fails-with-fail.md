---
symptom: "`Check base image pins` / `package-repos` fails with `FAIL  dnf   0  https://repo.tunaos.org/...` for every `repo.tunaos.org` pin, while the pins on other hosts pass ([run 51494436864](https://github.com/tuna-os/tunaOS/actions/runs/51494436864), [#5892](https://github.com/tuna-os/tunaOS/issues/5892))"
area: "build"
legacy_row: 253
---

# `Check base image pins` / `package-repos` fails with …

**Symptom:** `Check base image pins` / `package-repos` fails with `FAIL  dnf   0  https://repo.tunaos.org/...` for every `repo.tunaos.org` pin, while the pins on other hosts pass ([run 51494436864](https://github.com/tuna-os/tunaOS/actions/runs/51494436864), [#5892](https://github.com/tuna-os/tunaOS/issues/5892))

**Measured cause:** The host was removed on 2026-12-19 ([ADR 0019](../../adr/0019-packages-from-ghcr.md)). Builds read those paths from GHCR through `scripts/ghcr-repo-shim.py`, but `scripts/check-package-repo-pins.py` still asked the host.

**Fix:** The check asks the same shim, in its own process. HTTP 404 now means that no route or no file matches the path; 502 means that GHCR did not serve the artifact. The `ghcr-repo-shim:` lines in the log give the reason. Test: `tests/test_package_repo_pins_are_checked.py`.
