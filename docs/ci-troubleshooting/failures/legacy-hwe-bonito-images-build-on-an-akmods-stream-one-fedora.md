---
symptom: "HWE / bonito images build on an akmods stream one Fedora release behind (`coreos-stable-43` while bonito's base is `fedora-bootc:44`) ([#2518](https://github.com/tuna-os/tunaOS/issues/2518))"
area: "nvidia"
---

# HWE / bonito images build on an akmods stream one Fedora release behind …

**Symptom:** HWE / bonito images build on an akmods stream one Fedora release behind (`coreos-stable-43` while bonito's base is `fedora-bootc:44`) ([#2518](https://github.com/tuna-os/tunaOS/issues/2518))

**Measured cause:** The CoreOS akmods stream is hard-coded in two places that nothing derives from the base pin: the Justfile `coreos_stable_version` default and the `COREOS_STABLE_VERSION` fallback in `scripts/build-image-inner.sh`. Both now say `44`; `docs/FEDORA-BASE-POLICY.md` ("Executing a transition") lists them. Checked with `skopeo list-tags` on 2026-11-06: `ghcr.io/ublue-os/akmods-nvidia-open` and `ghcr.io/ublue-os/akmods` publish `coreos-stable-43` and `coreos-stable-44`; `coreos-stable-45` does not exist (only `coreos-testing-45`). Moving the stream does not by itself re-enable the EL10 `*-nvidia-hwe` cells; they stay `build_image: false` until a boot test mounts `/sysroot`.

**Fix:** Change both defaults together, and confirm the target tag exists before moving to the next release.
