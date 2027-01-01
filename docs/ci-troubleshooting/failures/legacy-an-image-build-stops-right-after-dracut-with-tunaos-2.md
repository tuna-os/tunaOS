---
symptom: "An image build stops right after dracut with `TUNAOS_INITRD_HOSTNAME_FAIL`, or with `initrd-hostname: neither IMAGE_NAME nor IMAGE_NAME_VARIANT is set` ([#4865](https://github.com/tuna-os/tunaOS/issues/4865))"
area: "boot"
---

# An image build stops right after dracut with `TUNAOS_INITRD_HOSTNAME_FAIL`, or with …

**Symptom:** An image build stops right after dracut with `TUNAOS_INITRD_HOSTNAME_FAIL`, or with `initrd-hostname: neither IMAGE_NAME nor IMAGE_NAME_VARIANT is set` ([#4865](https://github.com/tuna-os/tunaOS/issues/4865))

**Measured cause:** dracut copies `/etc/os-release` into the initramfs as `usr/lib/initrd-release`. PID 1 sets the hostname from its `DEFAULT_HOSTNAME`. On most bases dracut runs before `90-image-info.sh`, so the published yellowfin:base initramfs had no `DEFAULT_HOSTNAME` (live: `localhost login:`) and Fedora's says `fedora`. `initrd-hostname.sh` now sets the key before dracut; the check fails when the initramfs lacks it, names an upstream host, or disagrees with os-release.

**Fix:** The Containerfile stage must export `IMAGE_NAME` or `IMAGE_NAME_VARIANT` as ENV, not only ARG. A new dracut call that runs before `90-image-info.sh` must run `initrd-hostname.sh` (or `bootc/dracut-config.sh`) first.
