---
symptom: "Every EL10 `*-nvidia` build stops with `curl: (7) Failed to connect to negativo17.org port 443` in `20-nvidia.sh` ([#6060](https://github.com/tuna-os/tunaOS/issues/6060), [run 51116477950](https://github.com/tuna-os/tunaOS/actions/runs/51116477950))"
area: "nvidia"
legacy_row: 289
---

# Every EL10 `*-nvidia` build stops with …

**Symptom:** Every EL10 `*-nvidia` build stops with `curl: (7) Failed to connect to negativo17.org port 443` in `20-nvidia.sh` ([#6060](https://github.com/tuna-os/tunaOS/issues/6060), [run 51116477950](https://github.com/tuna-os/tunaOS/actions/runs/51116477950))

**Measured cause:** The overlay read its repo file from negativo17.org with no second source. The akmods bundle has the driver and EPEL has the EGL libraries; only `nvidia-driver-selinux` is on negativo17.org alone.

**Fix:** When the site does not answer, the EL10 overlay takes that one RPM from the digest-pinned `nvidia-driver-selinux-el10` copy (`image-versions.yaml`), after an `rpmkeys` check against `build_scripts/keys/RPM-GPG-KEY-negativo17`. A bundle without the matching driver, or a Fedora bundle, still stops the build. Do not drop the SELinux dependency.
