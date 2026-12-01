# Draft MR: disk: Show bus and device path in the disk row

Submit `patches/0011-*.patch` to https://gitlab.gnome.org/Teams/STF/setup.
Do NOT post from an agent account; a human submits this file's content.
Replace the placeholder author (`contrib@tunaos.invalid`) with your
own identity first (`git commit --amend --author` after `git am`).

## Title

disk: Show bus and device path in the disk row

## Description

The disk row subtitle only says whether the disk is empty, and the icon
is always the USB drive. Two disks of the same size, or a virtual disk,
cannot be told apart. This prefixes the subtitle with the bus (from the
candidate device subsystem) and the device node, and picks the icon from
the bus. A missing subsystem or node is left out.

## Checklist

- Patch applies on the pinned commit in `PIN` after 0001-0009.
- Display-only; no change to the `ListCandidateDevices` call.
- Not compiled by the author (no Rust toolchain on the dev host); CI builds it.
