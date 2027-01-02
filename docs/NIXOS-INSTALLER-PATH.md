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
  kernel argument. Icefish carries it in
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

The image-based installer installs encrypted only. On a machine with a TPM2
the root is LUKS keyed to TPM2 with PCR 7, plus a recovery key. Without a
TPM2 it is passphrase-only LUKS (see the last bullet). For Icefish:

- Enrolment happens on the first installed boot, not from the live system.
  The live and installed boots measure different PCR 7 values, so a key
  enrolled from the live system does not unseal on the installed root
  ([`LUKS-TPM.md`](LUKS-TPM.md), #679, #680). The installer sets a passphrase
  and recovery key and stages a one-time enrolment for the next boot. The
  image does not need TPM-bound root encryption built in. nixos-bootc lists
  that as not done and it is not a blocker.
- The installed NixOS initrd is systemd-based, so it can unlock with
  `systemd-cryptsetup`. A run must prove the passphrase prompt on the first
  boot, the enrolment, and the passphrase-free unlock on the second boot; this
  is `unproven` today.
- Without a TPM2 the installer offers a passphrase page and keeps the root
  encrypted (passphrase only, no enrolment), as the existing gnome-setup
  patch 0005 does; it never falls back to an unencrypted install. Whether
  Icefish should instead reject TPM-less installs is an open product choice
  and `unproven`: no gate rejects that path today.

## Evidence for the real-hardware USB install

This step stays separate and later. It counts only with:

- a green 7-stage run id for `icefish:gnome` on USB and CD, from a published
  `:gnome` image;
- a run on real hardware with Secure Boot and a TPM2: write the medium from
  the browser ISO builder, boot, install, reboot, unlock;
- screenshots of each stage that someone opened and checked, kept outside git,
  with their location named in the PR.

Until then the item stays `unproven` on every public page.

## Status

| Item | State |
|---|---|
| Decide between options 1 and 2 | Done: option 2 (this page) |
| Live payload in the image | Merged: `medium-live.nix`, #5302, #5371 |
| `icefish:gnome` medium cell | [#6671](https://github.com/tuna-os/tunaos/pull/6671), not promoted. Run 53168591361 passed stage 1 and failed stage 2 on USB and CD. Needs a new published `:gnome` and a green 7-stage run on both |
| Encryption | Open. The image-based installer installs encrypted only: TPM2 PCR 7 and a recovery key with a TPM2, passphrase-only without one. nixos-bootc does not list TPM-bound root encryption as done |
| Install from USB on real hardware, with screenshots | Open. No hardware run yet |

Update this table when a PR promotes the cell and when the hardware run
happens.
