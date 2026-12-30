---
symptom: "All three flounder-sid `*-nvidia` builds fail in `debian-nvidia-kernel-hold.sh` with `ERROR: nvidia-kernel-dkms 550.163.01-6 does not build on kernel 7.3 (ceiling 7.2)` (runs 44600326466, 45891826709; #4413)"
area: "nvidia"
---

# All three flounder-sid `*-nvidia` builds fail in `debian-nvidia-kernel-hold.sh` with …

**Symptom:** All three flounder-sid `*-nvidia` builds fail in `debian-nvidia-kernel-hold.sh` with `ERROR: nvidia-kernel-dkms 550.163.01-6 does not build on kernel 7.3 (ceiling 7.2)` (runs 44600326466, 45891826709; #4413)

**Measured cause:** The ceiling for `550.163.01-6` was measured only to 7.2. Then sid moved to `7.3.6+deb14-amd64` and dropped every 7.2 kernel, so the ceiling had no archive kernel under it. The driver was not broken. Measured in `debian:sid` (2026-12-01): `-6` builds on `7.3.6+deb14-amd64` (`dkms status`: `nvidia-current/550.163.01, 7.3.6+deb14-amd64, x86_64: installed`). Experimental `555.58.02-5` also builds on 7.3.6.

**Fix:** Ceiling for `550.163.01-6` and later is now 7.3. Use the measurement in the row above each time sid moves to a new kernel series. `tests/regressions/test_issue_4413_flounder_sid_nvidia_builds_on_kernel_7_3.py`
