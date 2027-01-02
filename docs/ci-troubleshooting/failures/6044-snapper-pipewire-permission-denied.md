---
symptom: "failed to create context: Permission denied"
area: "ci"
---

# Snapper: PipeWire fails on some session starts with "Permission denied"

## Symptom

From the Build Snapper gates of 2026-12-22 (runs 51100681243 and 51100954922):

```
core-desktop pipewire[…]: default: failed to create context: Permission denied
core-desktop pipewire[…]: pw.conf: … could not load mandatory module "libpipewire-module-protocol-native": Permission denied
core-desktop pipewire.wireplumber-bin[…]: Failed to connect to PipeWire
core-desktop systemd[…]: snap.pipewire.wireplumber-bin.service: Failed with result 'exit-code'.
```

Sound and screen sharing (which uses PipeWire) may not work. No gate failed on
it: the boot gate only warned (#6776).

## Cause

AppArmor denies the lock file `/run/user/<uid>/pipewire-0.lock`. The
`pipewire` interface of snapd (`interfaces/builtin/pipewire.go`) allows
`pipewire-0` and `pipewire-0-manager` in `/run/user/<uid>/`, and not the lock
file the server takes before it binds the socket. The failure also appears in
logs from before #6016, so those changes did not cause it. See
[5652](5652-snapper-session-runs-but-screen-is-empty.md) for the denial in the
session report.

## Fix

- `snapper/snapd/0009-pipewire-lock-file.patch` adds
  `owner /run/user/[0-9]*/pipewire-[0-9]*.lock rwk,` to the permanent slot
  snippet of the interface (the pipewire snap runs the server; client plugs
  do not touch the lock file).
  `build_snapd` in `snapper/ci.sh` applies it with the other patches.
- `pipewire_gate` in `snapper/ci.sh` fails the boot gate (`::error::`, exit 1)
  when the `SNAPPER-PIPEWIRE` line of the last report is missing or is not
  `pipewire=active wireplumber=active`. Desktops that seed no `pipewire.snap`
  (`kde`) are not checked.
- Regression test: `tests/regressions/test_issue_6044_snapper_pipewire_lock_file.py`.

## Status

Unproven. The rule is read from the snapd source and from the denial log. No
Snapper session has run with it; the merge_group boot gate over the seven
desktops measures it. Second-login behaviour, real sound output, a normal
(non-gate) account and whether a later restart recovers are not tested.
