---
symptom: "After `bootc upgrade` on wootc-installed Debian or Ubuntu images, `bootc status` reports a queued rollback when none is queued ([#4843](https://github.com/tuna-os/tunaOS/issues/4843))"
area: "boot"
---

# After `bootc upgrade` on wootc-installed Debian or Ubuntu images, `bootc status` reports …

**Symptom:** After `bootc upgrade` on wootc-installed Debian or Ubuntu images, `bootc status` reports a queued rollback when none is queued ([#4843](https://github.com/tuna-os/tunaOS/issues/4843))

**Measured cause:** bootc v1.16.10 reports a false queued rollback with the GRUB BLS layout.

**Fix:** Set the apt image pin to `bootc_apt` v1.16.11 after publishing the separate toolchain tags. `build-toolchain.yml` run 50613172564 published all four versioned sid/trixie amd64/arm64 tags.
