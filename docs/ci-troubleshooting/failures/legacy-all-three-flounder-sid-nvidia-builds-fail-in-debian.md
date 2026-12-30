---
symptom: "All three flounder-sid `*-nvidia` builds fail in `debian-nvidia-kernel-hold.sh` with `ERROR: nvidia-kernel-dkms 550.163.01-6 does not build on kernel 7.2 (ceiling 7.1), and the archive no longer carries a linux-image-*-amd64 at or below 7.1` (run 42156541100; #3692, #3685); the `Manifest` job then adds an unrelated-looking `cat: '/tmp/artifacts/*.txt': No such file or directory`"
area: "nvidia"
---

# All three flounder-sid `*-nvidia` builds fail in `debian-nvidia-kernel-hold.sh` with …

**Symptom:** All three flounder-sid `*-nvidia` builds fail in `debian-nvidia-kernel-hold.sh` with `ERROR: nvidia-kernel-dkms 550.163.01-6 does not build on kernel 7.2 (ceiling 7.1), and the archive no longer carries a linux-image-*-amd64 at or below 7.1` (run 42156541100; #3692, #3685); the `Manifest` job then adds an unrelated-looking `cat: '/tmp/artifacts/*.txt': No such file or directory`

**Measured cause:** The kernel-ceiling table in `build_scripts/overlay/debian-nvidia-kernel-hold.sh` was keyed on the upstream version (`550.*` capped at 7.1), written when Debian's driver could not build on 7.2 (#2696). Debian then uploaded `550.163.01-6` (2026-11-01), which backports the `strncpy`/`drm_atomic_commit_struct` changes "to fix kernel module build for Linux 7.2", and sid dropped every kernel at or below 7.1, so the stale ceiling became unsatisfiable. Measured in `debian:sid` (2026-11-06): `-6` builds on `7.2.15+deb14-amd64` (`dkms status`: installed). The ceiling is now keyed on the Debian revision (`550.163.01-6` and later cap at 7.2; earlier revisions stay 7.1 and fail closed). The `cat` error is only the Manifest job finding no artifacts because the image build failed; fix the build, not that step.

**Fix:** Re-measure and re-key the table whenever a Debian driver upload claims a new kernel: `podman run --network=host debian:sid`, enable non-free, install `linux-headers-amd64 nvidia-kernel-dkms`, expect `dkms status` = installed. Never raise a ceiling from a changelog alone. `tests/regressions/test_issue_3692_flounder_sid_nvidia_builds_on_kernel_7_2.py`
