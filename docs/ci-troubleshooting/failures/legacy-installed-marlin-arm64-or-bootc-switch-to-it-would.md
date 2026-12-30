---
symptom: "Installed `marlin` arm64 (or `bootc switch` to it) would fail in `ostree-prepare-root` at first boot because the root cannot be mounted ([#2903](https://github.com/tuna-os/tunaOS/issues/2903)); unverified on hardware"
area: "boot"
---

# Installed `marlin` arm64 (or `bootc switch` to it) would fail in `ostree-prepare-root` at …

**Symptom:** Installed `marlin` arm64 (or `bootc switch` to it) would fail in `ostree-prepare-root` at first boot because the root cannot be mounted ([#2903](https://github.com/tuna-os/tunaOS/issues/2903)); unverified on hardware

**Measured cause:** `ostree-layout.sh` wrote `[composefs] enabled = yes` for every variant, and composefs mounts its metadata image as EROFS. Arch Linux ARM's `linux-aarch64` config (`archlinuxarm/PKGBUILDs` `core/linux-aarch64/config`, 7.3.1-1, checked 2026-11-06) still has `# CONFIG_EROFS_FS is not set`, and `dracut-config.sh` then leaves erofs out of the initramfs.

**Fix:** `Containerfile.arch` sets `TUNAOS_COMPOSEFS=no` when `uname -m` is `aarch64` (traditional ostree), per the maintainer decision on #2903. ALARM's 7.4.0-3 config has `CONFIG_EROFS_FS=m` but still no `CONFIG_FS_VERITY` (row 249), so delete the conditional only when ALARM enables `CONFIG_FS_VERITY`. Pinned by a bats case in `tests/bats/test_bootc_ostree_layout.bats`. No arm64 install-and-boot was run. To run one, dispatch `arm64-boot-probe.yml` ([arm64 boot probe](../../PIPELINE.md#arm64-boot-probe)).
