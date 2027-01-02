# NixOS base: installer path

This page records the installer decision for
[#5244](https://github.com/tuna-os/tunaos/issues/5244), part of the NixOS base
epic [#5246](https://github.com/tuna-os/tunaos/issues/5246). The base is
Icefish ([`icefish/`](../icefish/README.md)).

## Why Tacklebox does not apply

Tacklebox finds the kernel at `/usr/lib/modules/<kver>/{modules.dep,vmlinuz}`
and adds its dracut modules with the image's dracut. An Icefish image has
neither. The kernel and initrd are in `/nix/store` and inside the UKI, and
NixOS builds its own systemd initrd.

## Decision: join the image-based installer (option 2)

Icefish uses the installer medium ([`installer-medium/`](../installer-medium/README.md)),
not the NixOS installer as a separate image. Reasons:

- One installer stack for every base. Option 1 (a `cd-dvd` NixOS installer
  that holds the OCI image) would be a second stack to sign, test and document.
- The spike ([#5240](https://github.com/tuna-os/tunaos/issues/5240)) showed
  that `bootc install to-disk --composefs-backend` and the UKI boot work.
- The medium boots the same disk image that it installs, as a live system. The
  payload is dormant in the image and starts only with the `tunaos.live`
  kernel argument. Icefish `:gnome` carries it in
  [`icefish/modules/medium-live.nix`](../icefish/modules/medium-live.nix), the
  NixOS form of `installer-medium/Containerfile.live`. Cells declare this with
  `live_payload = "image"` (#5291, #5302).

Option 3 (flashable disk images with `image.repart`) stays open: nixos-bootc
has not done it.

## How this sits against #5291 and #5486

- [#5291](https://github.com/tuna-os/tunaos/issues/5291): a cell boots a
  prebuilt live image (`live_payload = "image"`). This is the route taken here.
  The disk image that is installed is the one that boots live.
- [#5486](https://github.com/tuna-os/tunaos/issues/5486): a live medium image
  built in Nix. It changes how the live medium is built, not which installer
  runs. If it lands, the installer stack stays fishermand plus a native
  frontend; only the source of the live image moves. It does not reopen
  option 1.

## What fishermand needs for the composefs backend

Icefish is a sealed UKI image, so the install must be
`bootc install to-disk --composefs-backend`. Three things must hold. The
7-stage e2e does not assert all of them today, so a green run alone does not
prove them. Each needs its own check, and until it exists the item is
`unproven`:

- fishermand passes `--composefs-backend` for a cell that declares composefs,
  and does not look for `/usr/lib/modules/<kver>` (the Tacklebox layout).
  Evidence: the fishermand log of the run shows the flag and no lookup of that
  path. No stage asserts this yet.
- The target gets the UKI in the ESP and the systemd-boot entry, not a GRUB
  config. Evidence: the installed ESP-chain record of the run. It is
  evidence-only today; a check must fail the stage when the UKI or the entry
  is missing.
- The post-install hooks that assume an ostree root skip cleanly on a composefs
  root (see `installer-medium/docs/btrfs-seed-migrate-hook.md`). Evidence: the
  hook log shows a skip. No stage asserts this yet.

## Encryption (TPM2)

The image-based installer installs encrypted only. The `tpm_seal` table in
[`SECURE-BOOT.md`](../installer-medium/docs/SECURE-BOOT.md) (section "PCR 7 and
the TPM2 slot") and the pinned installer agree except for one row, so a TPM2
alone does not decide the outcome:

- `enrolled-db`, `enrolled-mok` and `distro-on`: the root is sealed to PCR 7,
  plus a recovery key.
- `setup-mode`: sealed after enrolment.
- `not-enrolled`, `no-uefi` and `secure-boot-off`: no TPM slot; the root
  unlocks with the passphrase or the recovery key, also when a TPM2 is
  present.

`secure-boot-off` follows the pinned installer, not the `SECURE-BOOT.md` row
(`now`), which is stale: the `fisherman_ref` comment in `tunaos.toml` says
SysInstall Run seals no TPM key with Secure Boot off (#615,
tuna-os/ohio#590), and gnome-setup patch 0013 (`secure_boot_enabled()` reads
the `SecureBoot` efivar) shows the passphrase page there. `SECURE-BOOT.md` is
not changed in this PR, so the two pages disagree until it is corrected.

Which of these states Icefish reaches is `unproven`: Icefish does not sign
systemd-boot or the UKI (see the icefish row in
[`retire-path.md`](../installer-medium/docs/retire-path.md)). For Icefish:

- `SECURE-BOOT.md` recorded equal PCR 7 values for the supported chains and
  for Secure Boot off. Icefish's live and installed PCR 7 values have not been
  measured (`not run`), so its seal timing is `unproven`. A VM run that reads
  PCR 7 on both boots must settle it. The image does not need TPM-bound root
  encryption built in; nixos-bootc lists that as not done and it is not a
  blocker.
- The installed NixOS initrd is systemd-based, so it can unlock with
  `systemd-cryptsetup`. A Secure Boot-on run must prove the passphrase prompt
  on the first boot, the enrolment, and the passphrase-free unlock on the
  second boot (a TPM behaviour that cannot occur with Secure Boot off); this
  is `unproven` today.
- Without a TPM2 (gnome-setup patch 0005), or with Secure Boot off even when a
  TPM2 is present (patch 0013), the installer offers a passphrase page and
  keeps the root encrypted with the chosen passphrase plus the recovery key and
  no TPM slot; it never falls back to an unencrypted install. Whether
  Icefish should instead reject TPM-less installs is an open product choice
  and `unproven`: no gate rejects that path today.

## Evidence for the real-hardware USB install

This step stays separate and later. It counts only with:

- a green 7-stage run id for `icefish:gnome` on USB and CD, from a published
  `:gnome` image;
- a run on real hardware with Secure Boot off (`secure-boot-off`): write the
  medium from the browser ISO builder, boot, install, reboot, unlock. With the
  pinned installer this shows the passphrase page and a passphrase or
  recovery-key unlock, with no TPM slot. It does not show a PCR 7 seal or a
  passphrase-free unlock;
- screenshots of each stage that someone opened and checked, kept outside git,
  with their location named in the PR.

A Secure Boot-on hardware run with a TPM2 is the only run that can show a
PCR 7 seal. It is `not run`. It waits until Icefish signs both
systemd-boot and the UKI, either with the tunaOS key or with the machine's own
key enrolled through the `tunaos-key` / `setup-mode` flow in `SECURE-BOOT.md`
(the enrolment material must be available). Enrolling a key alone does not
boot unsigned binaries. That signing work is not done.

Until then the item stays `unproven` on every public page.

## Status

| Item | State |
|---|---|
| Decide between options 1 and 2 | Done: option 2 (this page) |
| Live payload in the image | Merged: `medium-live.nix`, #5302, #5371 |
| `icefish:gnome` medium cell | [#6671](https://github.com/tuna-os/tunaos/pull/6671), not promoted. Run 53168591361 passed stage 1 and failed stage 2 on USB and CD. Needs a new published `:gnome` and a green 7-stage run on both |
| Encryption | Open. The image-based installer installs encrypted only and follows the pinned installer (see Encryption above): a TPM slot only with Secure Boot on (PCR 7 seal) or after enrolment (`setup-mode`); passphrase plus recovery key with no TPM slot otherwise, including Secure Boot off. This differs from the stale `secure-boot-off` row (`now`) of the `tpm_seal` table in `SECURE-BOOT.md`. Which state Icefish reaches is unproven. nixos-bootc does not list TPM-bound root encryption as done |
| Install from USB on real hardware, with screenshots | Open. No hardware run yet |

## Live medium checklist ([#5486](https://github.com/tuna-os/tunaos/issues/5486))

The design is the one above: no separate `icefish-live` image. Today only the
`:gnome` image carries the payload, dormant (`flake.nix` defines only
`medium-payload-gnome`; `base` and the other desktops get `null`). The
`tunaos.live` kernel argument starts it. The flake reads the pins from this tree: `fisherman_ref` in `tunaos.toml`
(`[installer_medium]`) and `GNOME_SETUP_PIN` in
`installer-medium/frontends/gnome-setup/PIN`. It fetches each source at that
revision with `builtins.fetchGit` and builds `fishermand` and `gnome-setup`
from it. It does not compare the pins with anything else. Only the gnome-setup
pin applies to Icefish today: `installer-medium/frontends/rune/PIN`
(`INSTALLER_PIN`) pins the frontends of the other desktops, which Icefish does
not package.

| Item of #5486 | State |
|---|---|
| Live user, `fishermand`, GNOME frontend, live units | Done in `icefish/modules/medium-live.nix`, shipped in `:gnome` |
| Frontends for KDE, COSMIC, niri, XFCE | Open. Icefish packages only gnome-setup; a cell for each other desktop follows its package |
| `icefish-firstboot` off in the live image | Done: the unit has `ConditionKernelCommandLine=!tunaos.live` |
| initrd: gpt-auto, LUKS2, TPM2 | Configured (`forceLuksSupportInInitrd`, `boot.initrd.systemd.tpm2.enable`). The VM test `icefish/tests/tpm2-unlock.nix` (`checks.x86_64-linux.icefish-tpm2-unlock`, run by the `tpm2-unlock` job of `build-icefish.yml`) reads those initrd settings from the gnome image, encrypts with a TPM2 token and boots with no passphrase. The LUKS root is named on the kernel command line (`rd.luks.name=`), so the test covers `forceLuksSupportInInitrd`, the TPM2 unlock and the initrd drivers. It does not cover gpt-auto discovery of a LUKS2 root partition, or the composefs root of the image: both open. Unproven until a CI run of the job passes |
| Publish `icefish-live:<desktop>`, signed | Not done by design: the `:gnome` image is the medium payload and `build-icefish.yml` already signs it. A new tag needs the owner's OK |
| Secure Boot `tunaos-key` files under `/usr/lib/tunaos/secure-boot/` | Open. Icefish does not sign systemd-boot or the UKI |
| CD boot | Done in the initrd: `medium-live.nix` installs the `61-medium-sr0.rules` udev rule (the NixOS form of the `90medium-sr0` dracut module) and the `loop` module (tunaOS runs 46972615598 and 47010241407). Unproven for the medium cell: run 53168591361 passed stage 1 on CD and failed stage 2 (no `python3` in the live session) |
| `icefish-firstboot` when the installer made the account | In the unit: its script exits when `/etc/passwd` has a regular user (UID 1000 to 59999). Unproven on an installed Icefish: no run is named for it |
| fishermand on a UKI target | Open. Tracked in [tuna-os/installer#524](https://github.com/tuna-os/installer/issues/524), named in the maintainer's design comment on #5486 |

Update this table when a PR promotes the cell and when the hardware run
happens.
