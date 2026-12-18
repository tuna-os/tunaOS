# Hybrid medium

`repart/build-hybrid.sh` writes one file that boots as a CD and as a `dd`'d USB
disk (tunaOS#4913). `repart/verify-hybrid.sh` runs after the write and fails the
build unless the file meets all of these checks:

- the GPT has exactly one EFI System partition (ESP);
- the El Torito catalog has a UEFI boot image;
- the boot image starts at the ESP; and
- the boot image covers the whole ESP.

`verify-hybrid.py` reads the `sfdisk --json` and `xorriso` reports. It compares
bytes, because `sfdisk` counts logical disk sectors and El Torito counts
2048-byte ISO sectors. It reads the catalog's `Ldsiz` value. `xorriso` computes
its separate `img blks` value from the medium, so that value cannot reveal a
truncated catalog entry. A `Ldsiz` of zero or one means that the image extends
to the end of the medium.

## How each lane boots

| Lane | Firmware reads | Root |
|---|---|---|
| USB (`dd`) | the GPT; the ESP | the kernel scans partitions; `PARTUUID` resolves |
| CD, `-cdrom`, ISO writers | the El Torito image, which is the full ESP | the `90medium-sr0` dracut module runs `losetup -r -P` on `/dev/sr0`, so the same `PARTUUID`s appear |

The kernel and initrd of the live entry sit on the ESP, because a CD boot
cannot see `/boot`. `add-live-entry.sh` stops the build when fewer than 100 MiB
stay free on the ESP after the copy. The NVIDIA initrd is about 224 MB.

## Evidence

The CI boot harness (`scripts/installer-e2e/run_e2e.py`) boots the same bytes
twice: once with QEMU `-cdrom`, and once as USB storage. It runs all seven
stages on each lane. Scheduled run
[49034596692](https://github.com/tuna-os/tunaOS/actions/runs/49034596692)
passed `albacore:gnome` (GRUB) and `tromso:kde` (systemd-boot) on both lanes.

The published `albacore:gnome` installer image
`ghcr.io/tuna-os/installer:albacore-gnome-20261212` (manifest
`sha256:59ee42caf0efee9aa867babb4c8cbe0154ff306522839d6fc1ebd98e637a4f0a`)
holds a GPT ESP of 512 MiB. Its El Torito entry starts at the ESP and its
`Ldsiz` is zero, which means the image extends to the end of the medium.
The verifier in this tree asserts both facts. The older verifier checked
only the presence of an entry, not its extent.

## Third-party tools: not yet verified

No result is recorded for these, and none is claimed. Run each with the
published medium of a promoted cell and write the outcome here.

| Tool | Mode | Check | Result |
|---|---|---|---|
| Ventoy | ISO mode | boots live, installer page shows | not run |
| Ventoy | `dm` (grub2) mapping | `PARTUUID` still resolves | not run |
| Fedora Media Writer, balenaEtcher | raw write | `sfdisk --json /dev/sdX` still lists a GPT | not run |

Record the tool version, the host, the medium digest and the exact command.
For a raw write, compare `sfdisk --json` on the source and on the written
device: the GPT and the ESP start and size must be identical. For Ventoy, also
record the kernel command line and the output of `ls -l /dev/disk/by-partuuid/`
in the live session. A result of "boots" alone does not prove that the
installer can find the medium by `PARTUUID`.
