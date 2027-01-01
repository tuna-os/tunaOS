---
symptom: "`Unit Tests` fails and every test that uses the `service` fixture of `tests/test_installer_medium_migrate.py` ends in `TimeoutError: timed out`; the same tests pass on Fedora ([#4908](https://github.com/tuna-os/tunaOS/issues/4908))"
area: "installer"
legacy_row: 189
---

# `Unit Tests` fails and every test that uses the `service` fixture of …

**Symptom:** `Unit Tests` fails and every test that uses the `service` fixture of `tests/test_installer_medium_migrate.py` ends in `TimeoutError: timed out`; the same tests pass on Fedora ([#4908](https://github.com/tuna-os/tunaOS/issues/4908))

**Measured cause:** The fixture passed its socket with `sh -c 'exec 3<&N'`. `sh` is dash on Ubuntu, and dash refuses a file descriptor above 9 (`Bad fd number: 12`), so the service never started. Fedora's `sh` is bash, which takes any number. Reproduced locally: with dash 0.5.13.5 as `sh` and `pytest -n 2`, 7 of 24 tests timed out.

**Fix:** Start the helper with `bash -c`. Run a suite with dash first on `PATH` as `sh` to see this class of failure on a Fedora host.
