---
symptom: "An image build stops right after dracut with `TUNAOS_PLYMOUTH_FAIL variant=<v> theme=<t>`, or with `TUNAOS_PLYMOUTH_BLOCKED` and `is not an image that ships no plymouth on purpose` ([#4866](https://github.com/tuna-os/tunaOS/issues/4866))"
area: "boot"
---

# An image build stops right after dracut with …

**Symptom:** An image build stops right after dracut with `TUNAOS_PLYMOUTH_FAIL variant=<v> theme=<t>`, or with `TUNAOS_PLYMOUTH_BLOCKED` and `is not an image that ships no plymouth on purpose` ([#4866](https://github.com/tuna-os/tunaOS/issues/4866))

**Measured cause:** `verify-plymouth-initramfs.sh` now runs after every build-time dracut run, on every family and in the cachyos and nvidia overlays. FAIL: the initramfs lacks the variant's theme, its plugin, its frames, or names another theme. BLOCKED: the image has no `plymouthd` or no `script.so`, so the distro splash would ship. Before #4866 the Arch, Debian, Gentoo and Ubuntu builds never ran the check, and EL10 only warned.

**Fix:** Read the `FAIL:` lines above the marker. For BLOCKED, install plymouth and its script plugin before the dracut run (a desktop list in `tunaos.toml`, or the base package list). Exempt an image only if it ships no splash on purpose: add it to `no_splash_reason` with the reason and a build log.
