# Not for submission as it is: an account page in the live installer

`patches/0012-*.patch` is specific to tunaOS. It hands the account to
`io.tunaos.Fisherman.ConfigureTarget`, an interface of the tunaOS installer
daemon, because `io.systemd.SysInstall.Run` takes no user. Do not send it to
https://gitlab.gnome.org/Teams/STF/setup.

## Title

installer: Let a distribution create the account during the install

## Description

A draft for an issue, for the owner to submit: gnome-setup in live mode has no
way to create the account of the installed system. An image whose first boot
has no account wizard needs one. Would upstream accept a `user` page in the
`live-initial-setup` mode, given a way in `io.systemd.SysInstall` (or a
pluggable backend) to pass the account to the install?
