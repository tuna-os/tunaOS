---
symptom: "marlin:pantheon: the greeter shows the same user twice after an image switch"
area: "installer"
---

# #5977: Pantheon greeter shows the same user twice after an image switch

## Symptom

marlin:pantheon: the greeter shows the same user twice after an image switch.

`marlin:pantheon`, image-installer run 50838111534 (nightly, 2026-12-21), USB
and CD lanes:

- Stage 5 (first boot): one "Tester" card (`usb-5-greeter.png`).
- Stage 7, after `bootc switch` and a reboot: two identical "Tester" cards
  (`usb-7-switch.png`, `cdrom-7-switch.png`), and again after the rollback
  (`usb-7-switch-rollback.png`).
- `usb-unlock-probe.png`, from the same system, shows one card.

The system has one account, uid 1000.

## Cause

Measured: one account, one card at stage 5, two cards at stage 7. The same
system showed one card in another screenshot, so timing matters.

Read from the source, not yet observed in a run: in io.elementary.greeter
8.1.2 (`src/MainWindow.vala`, the version Arch ships) `load_users()` adds a
card for every user in LightDM's list. It does not clear the old cards or
skip users that have one. It runs at startup and again on each `user_added`
signal, so one late `user_added` draws every account a second time.

Not known: why LightDM sends `user_added` for an account that is already in
its list. The harness records passwd, `/var/lib/AccountsService/users/`,
`ListCachedUsers`, `lightdm --show-config` and the journals at stages 5 and 7
(`PANTHEON_GREETER_PROBE` in `scripts/installer-e2e/guest_checks.py`), and
fails stage 5 and 7 when the card count exceeds the account count.

## Fix

Mitigation, in this repository:
`build_scripts/desktop/pantheon-lightdm-ordering.sh` installs
`/usr/lib/systemd/system/lightdm.service.d/50-tunaos-accounts.conf` with
`After=` and `Wants=accounts-daemon.service`, so LightDM's initial user list
is complete. Both Pantheon paths run it: `pantheon-session-setup.sh` (Arch and
Gentoo) and the pantheon block of `configure-desktop-runtime.sh` (Ubuntu).
`tests/test_pantheon_lightdm_ordering.py` covers it.

Still needed: the upstream fix in elementary/greeter, where `load_users()`
skips users that already have a card or clears the cards first. marlin uses
Arch's package, so it needs that fix or a TunaOS build of the package. Until
then a late `user_added` can still duplicate the cards, and the harness card
count at stages 5 and 7 stays the check.
