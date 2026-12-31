# Draft MR: installer: Ask for a disk passphrase when Secure Boot is off

Submit `patches/0013-*.patch` to https://gitlab.gnome.org/Teams/STF/setup.
Do NOT post from an agent account; a human submits this file's content.

## Title

installer: Ask for a disk passphrase when Secure Boot is off

## Description

With Secure Boot off, a TPM key with no PIN opens the disk for anything
started on the computer, so a stolen computer's disk is not protected.

This patch shows the `disk-passphrase` page on such machines too. The
service behind `io.systemd.SysInstall` must seal no TPM key there, or the
disk still unlocks by itself.

## Checklist

- Patch applies on the pinned commit in `PIN` after 0001-0012.
- Goes with 0005.
