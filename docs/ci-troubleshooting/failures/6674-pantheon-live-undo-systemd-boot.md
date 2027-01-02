---
symptom: "stale-vnc-frame: seed-upgrade-rollback"
area: "installer"
---

# 6674: Pantheon live-session removal has no login-screen picture

## Symptom

`marlin:pantheon` `btrfs_migrate` run 53196253939 is green, yet the
`usb-seed-reboot.png` picture is not a login screen.

## Cause

The Pantheon check needed no btrfs GRUB cell: since #6497 the btrfs seed of a
systemd-boot/composefs cell runs the migrate lane, and `marlin:pantheon` did.
All `seed-*` records passed and `seed-reboot` logged `medium-live-undo` removing
`/etc/lightdm/lightdm.conf.d/90-medium-live-autologin.conf` and `liveuser`.
The `seed-reboot` picture is the initial-setup "Select a Language" page. The
six later `seed-*` pictures are byte-identical to it, and `usb-stages.json`
reports `stale-vnc-frame: seed-upgrade-rollback` and
`guest-picture: none: the guest gave no picture`. The picture is a stale frame,
so it shows neither a login screen nor an automatic login.

## Fix

None yet. Done means a run whose `seed-reboot` picture shows the LightDM login
screen. Until then the claim is `unproven` (#6674).
