---
symptom: "`Build the medium` of a `secure_boot` run stops on a systemd-boot `distro-chain` cell (flounder, sailfin) with `secure-boot: REFUSED: ... BOOTX64.EFI: no .vendor_cert section; not a shim`, `REFUSED: shim missing: EFI/BOOT/BOOTX64.EFI`, or, with shim staged, `REFUSED: loader/keys present: distro-chain enrols no key` ([#4955](https://github.com/tuna-os/tunaOS/issues/4955))"
area: "installer"
legacy_row: 247
---

# `Build the medium` of a `secure_boot` run stops on a systemd-boot `distro-chain` cell …

**Symptom:** `Build the medium` of a `secure_boot` run stops on a systemd-boot `distro-chain` cell (flounder, sailfin) with `secure-boot: REFUSED: ... BOOTX64.EFI: no .vendor_cert section; not a shim`, `REFUSED: shim missing: EFI/BOOT/BOOTX64.EFI`, or, with shim staged, `REFUSED: loader/keys present: distro-chain enrols no key` ([#4955](https://github.com/tuna-os/tunaOS/issues/4955))

**Measured cause:** Reproduced with fixtures, not in a run. `bootc install --bootloader systemd` installs only systemd-boot, which `bootctl` also writes as `EFI/BOOT/BOOTX64.EFI`. The Debian and openSUSE images ship no shim, and nothing put one on the medium. `bootctl install` also always creates an empty `loader/keys` (`esp_subdirs` in `bootctl-install.c`, systemd v257.13, v262.2 and v263), and the check refused that directory.

**Fix:** The live layer of a Debian amd64 cell downloads `shim-signed`, through apt, and `secureboot.py stage-distro` verifies and stages shim and the signed systemd-boot before the check. The check refuses only content under `loader/keys` and names each file; an empty directory passes. A sailfin x86_64 cell downloads openSUSE's `shim` through the zypper path of `installer-medium/live-distro-shim.sh`, and `shim_loader = "grub.efi"` in `installer-medium/secure-boot/bases.toml` names the file that this shim starts ([#6131](https://github.com/tuna-os/tunaOS/issues/6131)). The sailfin cells are unproven with Secure Boot on: no medium was built or booted. Test: `test_distro_stage_completes_the_chain_of_a_systemd_boot_esp` in `tests/test_installer_medium_secure_boot.py`.
