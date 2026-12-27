---
symptom: "A flounder or flounder-sid build stops after the base install with `ERROR: verify-systemd-boot-signed: /usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed is missing`, `has no signature` or `does not chain to the Debian Secure Boot CA`; before the check, the image had no signed systemd-boot and a `distro-chain` installer medium had no file for Debian's shim to start ([#4955](https://github.com/tuna-os/tunaOS/issues/4955))"
area: "signing"
---

# A flounder or flounder-sid build stops after the base install with …

**Symptom:** A flounder or flounder-sid build stops after the base install with `ERROR: verify-systemd-boot-signed: /usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed is missing`, `has no signature` or `does not chain to the Debian Secure Boot CA`; before the check, the image had no signed systemd-boot and a `distro-chain` installer medium had no file for Debian's shim to start ([#4955](https://github.com/tuna-os/tunaOS/issues/4955))

**Measured cause:** `systemd-boot` depends on `systemd-boot-efi-signed \| systemd-boot-efi`. `Containerfile.debian` names `systemd-boot-efi` for Corral's backend probe, so apt takes the unsigned alternative: `apt-get install -s --no-install-recommends systemd-boot systemd-boot-efi` selects no signed package on trixie (257.13-1~deb13u1) and sid (262.2-1), measured 2026-11-25. A comment in the file said the opposite. `sbverify --list` exits 0 on an unsigned file and prints `No signature table present`, so its exit status proves nothing.

**Fix:** The install list names `systemd-boot-efi-<arch>-signed` too. `build_scripts/checks/verify-systemd-boot-signed.sh` runs in the next `RUN`: it reads the `sbverify --list` output and runs `sbverify --cert` with the pinned Debian Secure Boot CA (`build_scripts/checks/certs/`, DER sha256 `0796…f1a2`, the `.vendor_cert` of Debian's shim). When the check fails on sid, the signed package can be behind `systemd-boot-efi`: compare both versions with `apt-cache policy`. `tests/test_debian_signed_systemd_boot.py` covers the install list, the call and the script.
