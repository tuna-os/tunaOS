# Disk encryption & TPM2 auto-unlock

During installation, you choose a passphrase for the LUKS2 root filesystem. On the first boot, TunaOS enrolls the TPM2 auto-unlock key. After enrollment, the system boots without a passphrase prompt.

## Why TPM enrollment happens on first boot (not during the install)

TPM2 auto-unlock seals the key to the machine's measured boot state (PCR **7**, the Secure Boot state). The system measures PCR 7 after the installed system boots. The live installer measures a different PCR 7. If it enrolls the key, the installed system cannot unlock the disk. Universal Blue (`ublue-os-luks`), Bazzite, and Fedora Silverblue use this model. `bootc install` also follows it ([bootc#421](https://github.com/bootc-dev/bootc/issues/421)).

The installer sets a passphrase and schedules one-time enrollment for the next boot. On that boot, the installed system enrolls the TPM against its own PCR 7 and removes the staged key. You do not need to act. A `ConditionFirstBoot` oneshot does this ([fisherman#48](https://github.com/tuna-os/fisherman/pull/48)). An earlier version enrolled during installation. The key then failed to unseal on the installed system (tunaOS#679, tunaOS#680).

**First boot after install still shows the passphrase prompt once** — TPM2
isn't enrolled yet at that point, so the passphrase is still required. Every
boot after that should be prompt-free.

## Re-enrolling manually

You can also run enrollment by hand if you disabled it or need to re-seal after a firmware or Secure Boot change invalidates the old seal:

```sh
ujust enable-luks-tpm2          # TPM only
ujust enable-luks-tpm2 --pin    # TPM + a PIN you set
```

The recipes call `sudo tunaos-luks-tpm2-enroll`, which you can also run directly. The script seals the key to PCRs **7+14** (Secure Boot state and MokList/shim). It uses more PCRs than automatic first-boot enrollment, which uses PCR 7. The script asks for your current passphrase. To revert either type, run `ujust disable-luks-tpm2`.

> **Keep your passphrase.** A firmware update, a Secure Boot change, or a new MOK key changes PCR 7/14. The TPM will then refuse to unseal the key. Use your passphrase to unlock the disk. This is the security trade-off.

**TPM-only unlock does not stop a person who has the computer.** Automatic unlock protects a disk that leaves the computer. It does not protect the whole computer if someone steals it. PCR 7 and PCR 14 do not cover the kernel command line or the initramfs.

A person who can start the powered-off computer can edit the boot entry in the GRUB menu, for example add `rd.break` or `init=/bin/sh`. The TPM still releases the key, because the edit changes no sealed PCR. That person gets a root shell on the unlocked disk.

With Secure Boot off, nothing checks the boot files. A person can then start any kernel and initramfs, and the TPM still releases the key.

Variants that boot with systemd-boot are less exposed: it turns off its entry editor when Secure Boot is on. A Type #1 image (tromso, brussels) has an unsigned initramfs and command line, so the same limit applies there (see [SECURE-BOOT.md](../installer-medium/docs/SECURE-BOOT.md)).

> For a computer that leaves the house, run `ujust enable-luks-tpm2 --pin`. Each unlock asks for the PIN. Without a PIN, an install with a passphrase only is the stronger choice against theft.

## Variant support matrix

TPM2 auto-unlock needs the systemd `tpm2-tss` dracut module in the initramfs. The image build must also install TPM2 tools (such as `tpm2-tools`) because `dracut-install` omits modules with missing binaries. The machine must provide a working `/dev/tpmrm0` at boot. We can check two requirements from each base's package list and dracut config before boot. Only the runtime unlock needs an E2E boot test. The table marks each requirement:

| Variant | Base | Encrypted install (passphrase) | TPM2 userspace in initramfs | TPM2 auto-unlock | Notes |
|---------|------|-------------------------------|------------------------------|-------------------|-------|
| yellowfin | AlmaLinux Kitten 10 | ✅ (fisherman) | ✅ (RPM/dracut-config.sh probe) | _pending E2E_ | |
| skipjack | CentOS Stream 10 | ✅ | ✅ (RPM/dracut-config.sh probe) | ✅ `skipjack:tuna`, run 46213691137 | |
| albacore | AlmaLinux 10 | ✅ | ✅ (RPM/dracut-config.sh probe) | ✅ native installer e2e: run 46083821418 (TPM on, stage 5 boots the installed system without a prompt) | |
| bonito | Fedora 44 | ✅ | ✅ (RPM/dracut-config.sh probe) | ✅ `bonito:tuna`, run 46189487282; `bonito:kde`, `bonito:cosmic`, `bonito:xfce`, `bonito:niri`: see [What we can prove](WHAT-WE-CAN-PROVE.md) | |
| bonito-rawhide | Fedora Rawhide | ✅ | ✅ (RPM/dracut-config.sh probe) | _pending E2E_ | same Containerfile.el10 path as bonito |
| hummingbird | Fedora Hummingbird | ✅ | **Missing in the published image** (`hummingbird:tuna` has only the fido2 and pkcs11 plugins) | Fails: stage 5 of run 46235546660 asks for the passphrase | same Containerfile.el10 path as bonito Fix: tunaOS#5187 (merged) adds the `tpm2-tss` drop-in and the build check to the dnf path. Stages 4 and 5 are unproven until a rebuilt image is tested. |
| sailfin | openSUSE Tumbleweed | ✅ | ✅ (`tpm2.0-tools` installed; `tpm2-tss` requested in the dracut drop-in, build checks the token plugin) | _pending E2E_ | Until tunaOS#5175 the initramfs was built with `--omit tpm2-tss` and held no libtss2 and no `libcryptsetup-token-systemd-tpm2.so`, so a TPM-enrolled root asked for the passphrase. Needs a rebuilt image. |
| flounder | Debian 13 Trixie | ✅ | ✅ (`tpm2-tools` installed explicitly) | _pending E2E_ | |
| flounder-sid | Debian Sid | ✅ | ✅ (`tpm2-tools` installed explicitly) | _pending E2E_ | same `Containerfile.debian` path as flounder |
| grouper | Ubuntu 26.04 | ✅ | ✅ (`tpm2-tools` installed explicitly; dracut drop-in `25-tunaos-tpm2.conf` adds `tpm2-tss`; `finalize.sh` checks the token plugin) | ✅ `grouper:tuna`, run 46233709017 | composefs/systemd-boot |
| gurnard | Ubuntu 24.04 (Pantheon) | ✅ | ✅ (`tpm2-tools` installed explicitly; same drop-in and `finalize.sh` check as grouper, tunaOS#5142 and #5143) | ✅ `gurnard:pantheon`, run 46170085570 | same `Containerfile.ubuntu` path as grouper Until tunaOS#5141 the initramfs had `systemd-cryptsetup` but no libtss2 and no TPM2 token plugin, so the installed system stopped in the emergency shell. |
| marlin | Arch | ✅ | ✅ (`tpm2-tools` installed; `dracut-config.sh` requests `tpm2-tss` when `tpm2_pcrread` exists, build checks the token plugin) | Fails on the old image: `marlin:tuna`, run 46211392105 asked for the passphrase (before #5180). No run on a rebuilt image. | Until tunaOS#5175 `pacman` installed no `tpm2-tools`, the probe omitted the module and the initramfs had only the fido2 and pkcs11 token plugins: the installed system asked for the passphrase (marlin:tuna run 46211392105). Needs a rebuilt image. |
| guppy | Gentoo | ✅ | ✅ (`app-crypt/tpm2-tools` emerged; `dracut-config.sh` requests `tpm2-tss` when `tpm2_pcrread` exists, build checks the token plugin) | Fails on the old image: `guppy:xfce` and `guppy:kde`, runs 47232649155 and 47232639225, asked for the passphrase (before tunaOS#5414). No run on a rebuilt image. | Until tunaOS#5414 `Containerfile.gentoo` omitted `tpm2-tss` because the image had no `tpm2` binary. The initramfs had `systemd-cryptsetup` but no libtss2 and no `libcryptsetup-token-systemd-tpm2.so`, and the installer still enrolled the TPM. Needs a rebuilt image. |
| wolffish | Wolfi | ✅ | ✅ (`tpm2-tss` installed; Wolfi has no `tpm2-tools`, so `dracut-config.sh` names the token plugin and the four libtss2 libraries as `install_items`; the build checks them) | Fails on the old image: `wolffish:cosmic`, run 47905867282, asked for the passphrase. No run on a rebuilt image. | The base image had no libtss2 and the probe omitted the module: the initramfs had the pkcs11 token plugin and not the TPM2 one. Needs a rebuilt image. |

`tests/bats/test_luks_tpm2_support_matrix.bats` checks the ✅ rows of sailfin, marlin and guppy against their `tpm2` package and module request. The test fails if the code changes but the table does not.

`tests/bats/test_luks_tpm2_enroll_script.bats` checks the enrollment script and its `ujust` commands. It also checks that manual enrollment uses PCR 7+14. The first-boot oneshot uses PCR 7 ([fisherman#48](https://github.com/tuna-os/fisherman/pull/48)).

The native installer enrolls the TPM during the install, not on the first boot.
Stage 5 of the installer e2e boots the installed system with a TPM. The root
must open with no prompt. See [What we can prove](WHAT-WE-CAN-PROVE.md).

Filled in by the per-variant TPM-enrollment test: install → first installed
boot (passphrase, first-boot oneshot enrolls TPM2 in the background) → reboot
with no passphrase → confirm auto-unlock. `scripts/iso-e2e.sh --luks` with
`TUNAOS_E2E_VERIFY_TPM_AUTOUNLOCK=1` runs exactly this sequence and records
`TUNAOS_LUKS_E2E_TPM_AUTOUNLOCK_CONFIRMED` / `_FAILED` in the LUKS evidence
log. It's wired into `.github/workflows/luks-e2e.yml` via the
`tpm_autounlock` dispatch input (and a quarterly schedule) — narrowed to one
flavor per variant to bound cost. See the LUKS-TPM tracking issue
(tunaOS#680).

## Passphrase gate and independent encrypted qualification

The installed system keeps its normal `rhgb quiet` command line. The LUKS
gate no longer adds `console=ttyS0`, `rd.plymouth=0` or `plymouth.enable=0` to
the installed BLS entries, and it does not type into the serial console. It
observes the real Plymouth passphrase prompt on the framebuffer
(screendump/VNC plus OCR), types a wrong passphrase first and requires the
prompt to return without root mounting, then types the known passphrase with
QEMU monitor `sendkey`. `scripts/lib/luks_screen.py` retains one pre-entry
frame and no frame captured during secret entry; the helper redacts the
serial transcript with the passphrase value.

`TUNAOS_E2E_QUALIFY_ENCRYPTED=1` (the `qualify_encrypted` input) adds the
independent acceptance of #4090: an offline install, then an ISO-detached
cold boot and a separate warm boot, both with guest egress disabled, the
real passphrase prompt, GUI login, the same installed source identity and
distinct kernel boot IDs. `TUNAOS_E2E_QUALIFY_PLAIN=1` (the `qualify_plain`
input) runs the unencrypted leg: no passphrase prompt on either boot, GUI
login, the same identity and distinct boot IDs. Each leg runs in its own
invocation and emits `TUNAOS_LUKS_QUALIFY` / `TUNAOS_PLAIN_QUALIFY` stage
lines to `qualification-evidence.log`. Both legs are opt-in and are not a
fleet-wide gate. They require a dev ISO because the GUI login phase uses
the installed account over SSH. No qualification result is implied here;
the run itself is the evidence.
