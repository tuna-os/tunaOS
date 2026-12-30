---
symptom: "All three flounder-sid `*-nvidia` builds fail at `Setting up nvidia-kernel-dkms (550.163.01-5.1)` with `Building module(s)...(bad exit status: 2)` for `7.2.7+deb14-amd64`, then `dpkg: error processing package nvidia-kernel-dkms` and exit 100 (run 36083457907)"
area: "nvidia"
legacy_row: 52
---

# All three flounder-sid `*-nvidia` builds fail at …

**Symptom:** All three flounder-sid `*-nvidia` builds fail at `Setting up nvidia-kernel-dkms (550.163.01-5.1)` with `Building module(s)...(bad exit status: 2)` for `7.2.7+deb14-amd64`, then `dpkg: error processing package nvidia-kernel-dkms` and exit 100 (run 36083457907)

**Root cause:** **sid's kernel outran the only Debian nvidia driver.** `make.log`: `nvidia/os-interface.c:753:5: error: implicit declaration of function 'strncpy'`, since Linux 7.2 dropped it. Measured in debian:sid on 2026-09-25: 550.163.01 builds on 7.1.13 but fails on 7.2.7. The open 550 module (`__vm_flags`, `in_irq`) and experimental 555.58.02 (`VMA_LOCK_OFFSET`) also fail on 7.2.7, and no Debian suite has anything newer. The published parent `flounder:kde-sid` already shipped 7.2.7

**Fix:** `build_scripts/overlay/debian-nvidia-kernel-hold.sh`, called from `nvidia-debian/20-nvidia.sh`, swaps the nvidia overlay's kernel to the newest archive kernel at or below the driver's measured ceiling (550.x: 7.1). The swap follows the RPM path's `10-kernel-swap.sh`. When the archive has no such kernel, the build exits 1 and names the reason. Add a ceiling row only from a measured dkms build. Regression test: `tests/regressions/test_issue_2696_*` (tunaOS#2696)
