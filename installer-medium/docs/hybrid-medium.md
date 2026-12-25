# Hybrid medium

`repart/build-hybrid.sh` writes one file that boots as a CD and as a `dd`'d USB
disk (tunaOS#4913). `repart/verify-hybrid.sh` runs after the write and fails the
build unless the file has a GPT with an ESP and a UEFI El Torito boot image, and
its size is a multiple of 2048 bytes (`repart/pad-sector.sh` pads it first).

## How each lane boots

| Lane | Firmware reads | Root |
|---|---|---|
| USB (`dd`) | the GPT; the ESP | the kernel scans partitions; `PARTUUID` resolves |
| CD, `-cdrom`, ISO writers | the El Torito image, which is the full ESP | the `90medium-sr0` dracut module runs `losetup -r -P` on `/dev/sr0`, so the same `PARTUUID`s appear |

The kernel and initrd of the live entry sit on the ESP, because a CD boot
cannot see `/boot`. `add-live-entry.sh` stops the build when fewer than 100 MiB
stay free on the ESP after the copy. The NVIDIA initrd is about 224 MB.

## Proven lanes

Scheduled run 50487720334 proves the CD-ROM (`media=cdrom`) and USB (`dd`) lanes of the hybrid medium.
Each lane passes all seven stages for these cells:

| Boot loader | Cell | Job |
|---|---|---|
| GRUB with shim | `yellowfin:gnome` | 155796045245 |
| GRUB with shim | `albacore:gnome` | 155796045170 |
| systemd-boot | `marlin:gnome` | 155796050505 |
| systemd-boot | `brussels:xfce` | 155796052009 |

Source: scheduled run 50487720334 of `image-installer.yml` on `main` at
`d12a9bc6b393793ade6caffdf4616086c916cf78`, with `BOOT=both`.

A green job means both lanes and all seven stages. `run_cell` in
`scripts/installer-e2e/run_e2e.py` runs the `cdrom` and `usb` lanes, and it
returns 0 only when both lanes return 0. `finish()` sets exit code 3 when any
stage is not `pass`.

## Third-party tools

The workflow `hybrid-third-party.yml` tests them each night on `yellowfin:gnome`.
It builds the medium, makes a virtual disk for each lane, and boots that disk in
QEMU as a USB disk with Secure Boot off
(`scripts/installer-e2e/third_party.py`). A lane passes when OCR reads the
installer page off the screen and each `PARTUUID` of the medium resolves in the
live session. OCR looks for the `Search languages` box of the first page,
because the "Welcome" title above it changes language every 8 seconds.

| Lane | Disk |
|---|---|
| `ventoy-iso` | Ventoy 1.1.19 with the ISO on it, ISO mode |
| `ventoy-grub2` | the same, GRUB2 mode (the file name ends in `_vtgrub2`) |
| `bmaptool` | written by `bmaptool copy` |
| `caligula` | written by `caligula burn` 0.5.0 |

The writer lanes also require a GPT with an ESP in `sfdisk --json` after the
write. Change a result below only with the run id of that run. No lane proves
Fedora Media Writer or balenaEtcher: the job does not run them.

| Tool | Mode | Check | Result |
|---|---|---|---|
| Ventoy | ISO mode | boots live, installer page shows | unproven: `medium-exfat` (below) has no passing run |
| Ventoy | `dm` (grub2) mapping | `PARTUUID` still resolves | unproven: `No bootfile found for UEFI!`, run 51750266554 |
| `bmaptool` | raw write | GPT and ESP listed, the disk boots | proven, run 51750266554 |
| `caligula` | raw write | GPT and ESP listed, the disk boots | proven, run 51750266554 |
| Fedora Media Writer, balenaEtcher | raw write | `sfdisk --json /dev/sdX` still lists a GPT | not run |

Run 51750266554 booted the padded medium:

- Ventoy, both modes: the message "The size of the iso file ... is invalid" of
  run 51691625326 is gone. `repart/pad-sector.sh` pads the medium.
- Ventoy, ISO mode: GRUB starts the live entry and the kernel runs. The
  initramfs then reports that `/dev/disk/by-uuid/<root>` does not exist and
  enters emergency mode. The likely cause, not measured in the guest: Ventoy's
  virtual disc exists in the firmware only, and Linux has no `/dev/sr0` for
  `90medium-sr0` to attach.
  Since then `medium-exfat.sh` in `90medium-sr0` looks for the ISO while the
  root is missing. It uses `/dev/mapper/ventoy` if that exists. Otherwise it
  mounts each exFAT partition read-only and loop-attaches the `*.iso` (up to two
  folders deep) whose partition holds the root of the kernel command line. A
  lock lets one search run at a time, so the medium is attached once. No run
  has booted this.
  Icefish has no Ventoy ISO mode support: its initrd does not have
  `medium-exfat`. Neither has a UKI cell with no dracut, which has no live
  initrd to carry it.
- Ventoy, GRUB2 mode: `No bootfile found for UEFI!`. Ventoy 1.1.19 reads
  `grub.cfg` from fixed ISO 9660 paths such as `/boot/grub/grub.cfg` and
  `/EFI/BOOT/grub.cfg`. The medium has `EFI/<vendor>/grub.cfg` only. A file at
  one of those paths alone would not make the lane pass, because Linux still
  has to find the partitions inside the ISO.
- `bmaptool` and `caligula`: the installer page shows and all three
  `PARTUUID`s resolve.

The GRUB2 mode failure is a known failure in `third_party.py`. The job
tolerates only that signature on that lane, reports it as `known-failure`, and
fails when the lane passes or fails in another way. ISO mode has no tolerated
failure.

The Ventoy disk that holds the ISO stays mounted read-only in the live session.
`medium-migrate-btrfs` and `medium-migrate-finish` refuse it as a target.
Whether the installer's disk list leaves it out is unproven.

No run has booted the padded medium as a CD-ROM. This job boots USB only; the
CD-ROM lane is in `image-installer.yml`.
