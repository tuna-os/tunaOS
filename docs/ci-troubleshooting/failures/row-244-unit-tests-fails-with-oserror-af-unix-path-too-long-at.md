---
symptom: "`Unit Tests` fails with `OSError: AF_UNIX path too long` at the setup of a test that binds a socket; the same test passes locally ([#6098](https://github.com/tuna-os/tunaOS/pull/6098))"
area: "build"
legacy_row: 244
---

# `Unit Tests` fails with `OSError: AF_UNIX path too long` at the setup of a test that …

**Symptom:** `Unit Tests` fails with `OSError: AF_UNIX path too long` at the setup of a test that binds a socket; the same test passes locally ([#6098](https://github.com/tuna-os/tunaOS/pull/6098))

**Measured cause:** A Unix socket path holds at most 107 bytes. CI runs pytest with `-n auto`, and xdist adds `popen-gwN/` to `tmp_path`. A long test name and a real path such as `run/tunaos/io.tunaos.Install.Migrate` then pass the limit.

**Fix:** Bind below a short directory, `tempfile.TemporaryDirectory(dir="/tmp")`, not `tmp_path`. Reproduce it with `python3 -m pytest <file> -n 2 --basetemp=/tmp/pytest-of-runner/pytest-0`.
