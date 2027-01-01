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

The later run 52637888595 (`main`, 2026-12-29) failed stage 1 for
`brussels:xfce` on both lanes (#6449). Run 53091830167 (`main`, 2027-01-01)
passed stage 1 on both lanes again.

Run 52662493287 (`image-installer.yml` on `main`) shows that the medium padded to
2048 bytes boots as a CD. It covers only one GRUB cell, `yellowfin:gnome`, on the
CD-ROM lane under QEMU with Secure Boot off. The medium was 16795060224 bytes
(8200713 sectors of 2048 bytes). Stages 1 to 6 passed. Stage 7
(`switch-rollback`) failed in `bootc switch`
(`fsetxattr(security.selinux): Invalid argument`), so this is not a seven-stage
pass. The run's visual receipt is `failed` (About and greeter), and it ran no
USB lane.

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
| Ventoy | ISO mode | boots live, installer page shows | proven, run 51861539515 |
| Ventoy | `dm` (grub2) mapping | `PARTUUID` still resolves | proven, run 51895347639 |
| `bmaptool` | raw write | GPT and ESP listed, the disk boots | proven, run 51861539515 |
| `caligula` | raw write | GPT and ESP listed, the disk boots | proven, run 51861539515 |
| Fedora Media Writer, balenaEtcher | raw write | `sfdisk --json /dev/sdX` still lists a GPT | not run |

[Run 51861539515](https://github.com/tuna-os/tunaOS/actions/runs/51861539515)
is a dispatched run on `main` from 2026-12-25, on `yellowfin:gnome` (GRUB), with
each disk as a USB disk under QEMU:

- Ventoy, ISO mode: the installer page shows and all three `PARTUUID`s
  resolve.
- Ventoy, GRUB2 mode: `known-failure`, `No bootfile found for UEFI!`. The
  medium had `EFI/<vendor>/grub.cfg` only.
- `bmaptool` and `caligula`: the installer page shows and all three
  `PARTUUID`s resolve.

[Run 51895347639](https://github.com/tuna-os/tunaOS/actions/runs/51895347639)
proves GRUB2 mode on `yellowfin:gnome` (GRUB). It ran on the head `119735e77` of
[PR #6290](https://github.com/tuna-os/tunaos/pull/6290), not on `main`. Ventoy's
GRUB 2.04 showed a menu with the live entry only, the installer page showed and
all three `PARTUUID`s resolved.

That boot path is for GRUB cells. Ventoy 1.1.19 uses its own GRUB and reads
`grub.cfg` from fixed ISO 9660 paths such as `/EFI/BOOT/grub.cfg`.
`repart/iso-grub-stub.py` now writes that file too. It loads `EFI/tunaos-live/ventoy.cfg` from the ESP, which
`add-live-entry.sh` writes: one entry with plain `linux` and `initrd` commands,
the kernel and initrd copies on the ESP, and the options of the live entry.
The serial log of run 51895347639 does not show how the root was found, so it
is not measured that `medium-exfat.sh` found it. Systemd-boot cells have no
GRUB2 mode path.

In ISO mode, `medium-exfat.sh` in `90medium-sr0` looks for the ISO while the
root is missing. It uses `/dev/mapper/ventoy` if that exists. Otherwise it
mounts each exFAT partition read-only and loop-attaches the `*.iso` (up to two
folders deep) whose partition holds the root of the kernel command line. A
lock lets one search run at a time, so the medium is attached once. Which of
the two ways found the root in run 51861539515 was not measured: the logs do
not show it.

Before this module, run 51750266554 reached an emergency shell in ISO mode:
`/dev/disk/by-uuid/<root>` did not exist. The likely cause, not measured in the
guest: Ventoy's virtual disc exists in the firmware only, and Linux has no
`/dev/sr0` for `90medium-sr0` to attach.

Icefish has no Ventoy ISO mode support: its initrd does not have
`medium-exfat`. Neither has a UKI cell with no dracut, which has no live initrd
to carry it. The systemd-boot path, where `live.initrd` carries `medium-exfat`
and takes the exFAT module with `podman image mount`, is unproven.

No lane has a known failure in `third_party.py`: the job fails when any lane
fails.

The Ventoy disk that holds the ISO stays mounted read-only in the live session.
`medium-migrate-btrfs` and `medium-migrate-finish` refuse it as a target.
Whether the installer's disk list leaves it out is unproven.

This job boots USB only; the CD-ROM lane is in `image-installer.yml`. See
[Proven lanes](#proven-lanes) for the CD boot of the padded medium.
