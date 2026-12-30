---
symptom: "`skipjack` Build Image exits 1 at `dnf upgrade` in `10-base-packages.sh`: `package libsemanage-3.11-3.el10.x86_64 from baseos requires libselinux(x86-64) >= 3.11-1, but none of the providers can be installed`, and the same for `policycoreutils` and `libselinux-utils` (PR #6155, [#6085](https://github.com/tuna-os/tunaos/issues/6085))"
area: "workflow"
legacy_row: 256
---

# `skipjack` Build Image exits 1 at `dnf upgrade` in `10-base-packages.sh` …

**Symptom:** `skipjack` Build Image exits 1 at `dnf upgrade` in `10-base-packages.sh`: `package libsemanage-3.11-3.el10.x86_64 from baseos requires libselinux(x86-64) >= 3.11-1, but none of the providers can be installed`, and the same for `policycoreutils` and `libselinux-utils` (PR #6155, [#6085](https://github.com/tuna-os/tunaos/issues/6085))

**Measured cause:** The libselinux versionlock holds 3.10, newer SELinux userspace needs 3.11, and the base's `dnf.conf` sets `best=True`, so one such package fails the whole upgrade. Measured 2026-12-24 with the pinned base's own `dnf`. A test with a `dnf` stub that always succeeds cannot find this

**Fix:** Use `dnf upgrade --nobest`: `dnf` skips the five blocked packages and upgrades the rest. The kernel and libselinux checks after the upgrade stay. To test a resolver change, unpack the base image and run its `dnf` with `--assumeno` in `bwrap`, after the same versionlock commands as the build
