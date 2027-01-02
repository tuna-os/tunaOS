---
symptom: "stale-vnc-frame: seed-upgrade-rollback"
area: "installer"
---

# 6674: Pantheon live-session removal has no login-screen picture

## Symptom

`marlin:pantheon` `btrfs_migrate` run 53196253939 is green, yet the
`usb-seed-reboot.png` picture is not a login screen.

## Cause

Run 53196253939 (`btrfs_migrate` without `fishermand`, so no account):

The Pantheon check needed no btrfs GRUB cell: since #6497 the btrfs seed of a
systemd-boot/composefs cell runs the migrate lane, and `marlin:pantheon` did.
All `seed-*` records passed and `seed-reboot` logged `medium-live-undo` removing
`/etc/lightdm/lightdm.conf.d/90-medium-live-autologin.conf` and `liveuser`.
The `seed-reboot` picture is the initial-setup "Select a Language" page. The
six later `seed-*` pictures are byte-identical to it, and `usb-stages.json`
reports `stale-vnc-frame: seed-upgrade-rollback` and
`guest-picture: none: the guest gave no picture`. The picture is a stale frame,
so it shows neither a login screen nor an automatic login.

`io.elementary.greeter` launches Initial Setup itself when no account exists
(`build_scripts/desktop/pantheon-greeter-refresh.sh`), so the greeter showed the
language page. The six stale frames were a separate display fault of that run.

## Fix

No code change: the harness was not at fault. Run [53300551743](https://github.com/tuna-os/tunaos/actions/runs/53300551743)
used `fishermand`, which made the account `tester` (`account` in the `seed-reboot`
record). All five `seed-*` stages passed, `live-left` was empty, `medium-live-undo`
removed `/etc/lightdm/lightdm.conf.d/90-medium-live-autologin.conf` and `liveuser`,
and `usb-seed-reboot.png` (opened) shows the LightDM login screen with "Tester" and
a password field. The five later pictures are login screens with different clocks,
so none is stale. The claim is `proven` for installed digest `sha256:def40710ecc4`
on USB in QEMU with a TPM and Secure Boot off. Not run: a login, Secure Boot, CD.
The `seed-upgrade-rollback` record shows `unsupported transport "oci"` for
`bootc upgrade` from a local reference, so `bootc upgrade` is not shown.
