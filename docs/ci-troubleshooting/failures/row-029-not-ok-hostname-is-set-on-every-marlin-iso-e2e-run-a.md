---
symptom: "`not ok - hostname is set` on every marlin ISO e2e run; a booted marlin also lacks `hostname`"
area: "installer"
legacy_row: 29
---

# `not ok - hostname is set` on every marlin ISO e2e run; a booted marlin also lacks …

**Symptom:** `not ok - hostname is set` on every marlin ISO e2e run; a booted marlin also lacks `hostname`

**Root cause:** Two separate gaps were conflated. `scripts/e2e-smoke-checks.sh` asserted `test -n "$(hostname)"` over SSH; `build_scripts/checks/e2e-runtime-checks.sh` asserted the same thing **with** a `/proc/sys/kernel/hostname` fallback on the console of the SAME boot and passed at 6.77s. `hostname` is a net-tools/inetutils binary the Arch-based variants did not ship, so only the copy without the fallback saw an empty string. The smoke check was a check bug; tunaOS#3352 measured the underlying image omission directly: `command -v hostname` exits 1 and `pacman -Q inetutils` reports no package, while `hostnamectl` exists

**Fix:** The smoke copy was brought in line, and `Containerfile.arch` now explicitly installs Arch's `inetutils` package so `/usr/bin/hostname` is present. `tests/regressions/test_issue_3352_marlin_installs_hostname.py` pins the package contract. Benign artifact noticed while tracing it: the live squashfs carries an empty `/etc/hostname` the OS image does not have (podman's bind-mount placeholder, captured when the live rootfs is squashed); systemd falls back correctly
