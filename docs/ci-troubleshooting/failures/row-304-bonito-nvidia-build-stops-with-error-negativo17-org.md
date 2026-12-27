---
symptom: "Bonito NVIDIA build stops with `ERROR: negativo17.org does not answer and fedora-nvidia has no second source` in `20-nvidia.sh` ([#6060](https://github.com/tuna-os/tunaOS/issues/6060))"
area: "nvidia"
legacy_row: 304
---

# Bonito NVIDIA build stops with …

**Symptom:** Bonito NVIDIA build stops with `ERROR: negativo17.org does not answer and fedora-nvidia has no second source` in `20-nvidia.sh` ([#6060](https://github.com/tuna-os/tunaOS/issues/6060))

**Measured cause:** The Fedora (`*.fcNN`) path fetches `fedora-nvidia.repo` from negativo17.org and has no fallback. Measured 2026-12-26 for Fedora 44, x86_64 and aarch64: the bundle `ghcr.io/ublue-os/akmods-nvidia-open:coreos-stable-44-<arch>` holds the kmod, `nvidia-driver{,-libs,-common,-cuda,-cuda-libs}`, `nvidia-kmod-common`, `nvidia-modprobe`, `nvidia-settings`, `nvidia-persistenced`, `libnvidia-fbc`, `nvidia-libXNVCtrl` and `ublue-os-nvidia-addons`. A `dnf5 install` of those RPMs with Fedora 44, updates and RPM Fusion free and nonfree resolves with no negativo17 repo (264 packages x86_64, 263 aarch64); `egl-gbm`, `egl-wayland2`, `egl-x11` and `libglvnd-egl` come from Fedora. The one package only negativo17 carries is `nvidia-driver-selinux` (`nvidia-driver` recommends it `if selinux-policy-targeted`): `repoquery` finds it in fedora-nvidia 0.1-3.fc44 on both arches and in none of the other four repos. Not measured: `nvidia-container-toolkit`, which comes from the repo file in `ublue-os-nvidia-addons`, not negativo17. Table below

**Fix:** Left failing loudly: a Fedora copy of `nvidia-driver-selinux` needs a published package, and the owner's approval (#6060, 2026-12-22) covers the EL10 package only. Dropping the policy to get a green build is not allowed. To cover Bonito, the owner approves a signed, digest-pinned `nvidia-driver-selinux` `.fc44` copy, then the `epel-nvidia` branch's copy mechanism is reused for `fedora-nvidia`. Re-measure with the commands in this row
