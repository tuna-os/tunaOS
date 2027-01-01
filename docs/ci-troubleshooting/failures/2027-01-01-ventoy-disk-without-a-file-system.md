---
symptom: "wrong fs type, bad option, bad superblock on /dev/loop2p1"
area: "installer"
---

# A Ventoy lane cannot mount the disk that Ventoy just made

## Symptom

Run 53086464831 (`Hybrid medium third-party tools`, lane `ventoy-grub2`):

    wrong fs type, bad option, bad superblock on /dev/loop2p1

The other lanes of the run pass.

## Cause

`Ventoy2Disk.sh` says `/dev/loop2p1 NOT exist` between two checks that find it. The
node is away while udev reads the new partition table. The script then skips the exFAT
format, says that the install succeeded and exits 0.

## Fix

`make_ventoy_disk` in `scripts/installer-e2e/third_party.py` reads the type of the
first partition and installs Ventoy again, at most twice, when it is not exFAT.
