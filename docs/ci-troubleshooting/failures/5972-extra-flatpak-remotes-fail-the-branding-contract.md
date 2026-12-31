---
symptom: "TUNAOS_BRANDING_FAIL failed=flatpak.remotes after an upgrade or a move"
area: "branding"
---

# #5972: an extra Flatpak remote fails the runtime branding contract

## Symptom

TUNAOS_BRANDING_FAIL failed=flatpak.remotes after an upgrade or a move.

`TUNAOS_BRANDING_FAIL ... failed=flatpak.remotes` on an upgraded system (it
kept the `tuna-os` remote), or on a system moved from another distribution with
`bootc-rebase`. In the second case the extra remote was `mediawriter-origin`,
left by a `.flatpak` bundle install (tuna-os/escape-hatch#1013, runs
52846074843 and 52846077946).

## Cause

`check_flatpak_remotes` wanted the system remotes to equal the configured list.
`/var/lib/flatpak` survives an upgrade and a move, so every remote the user
had stays.

## Fix

The check passes when each configured remote is there at its URL, plus any
others. A Fedora remote still fails. The decision is in
[escape-hatch ADR 0002](https://github.com/tuna-os/escape-hatch/blob/main/docs/adr/0002-flatpak-remotes-after-a-move.md).
The build check, `verify-flatpak-remotes.sh`, stays strict.
