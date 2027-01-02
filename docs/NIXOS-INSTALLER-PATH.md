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

## Status

| Item | State |
|---|---|
| Decide between options 1 and 2 | Done: option 2 (this page) |
| Live payload in the image | Merged: `medium-live.nix`, #5302, #5371 |
| `icefish:gnome` medium cell | [#6671](https://github.com/tuna-os/tunaos/pull/6671), not promoted. Run 53168591361 passed stage 1 and failed stage 2 on USB and CD. Needs a new published `:gnome` and a green 7-stage run on both |
| Encryption | Open. The image-based installer installs encrypted only (TPM2 PCR 7 and a recovery key). nixos-bootc does not list TPM-bound root encryption as done |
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
| initrd: gpt-auto, LUKS2, TPM2 | Configured (`forceLuksSupportInInitrd`, `boot.initrd.systemd.tpm2.enable`). Open: a VM test that encrypts with a TPM2 token and boots with no passphrase (`icefish/tests/` has none with a TPM) |
| Publish `icefish-live:<desktop>`, signed | Not done by design: the `:gnome` image is the medium payload and `build-icefish.yml` already signs it. A new tag needs the owner's OK |
| Secure Boot `tunaos-key` files under `/usr/lib/tunaos/secure-boot/` | Open. Icefish does not sign systemd-boot or the UKI |
| CD boot | Done in the initrd: `medium-live.nix` installs the `61-medium-sr0.rules` udev rule (the NixOS form of the `90medium-sr0` dracut module) and the `loop` module (tunaOS runs 46972615598 and 47010241407). Unproven for the medium cell: run 53168591361 passed stage 1 on CD and failed stage 2 (no `python3` in the live session) |
| `icefish-firstboot` when the installer made the account | In the unit: its script exits when `/etc/passwd` has a regular user (UID 1000 to 59999). Unproven on an installed Icefish: no run is named for it |
| fishermand on a UKI target | Open. Tracked in [tuna-os/installer#524](https://github.com/tuna-os/installer/issues/524), named in the maintainer's design comment on #5486 |

Update this table when a PR promotes the cell and when the hardware run
happens.
