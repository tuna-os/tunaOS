---
symptom: "`not ok - graphical.target is active` and `not ok - systemd unit graph verifies (graphical.target)` on **every** installed-system run, on **every** desktop — including LUKS installs that pass end-to-end (measured: marlin:cosmic at 11.7s under greetd, marlin:kde at 12.4s under sddm, both `TUNAOS_LUKS_E2E_PASS`)"
area: "boot"
legacy_row: 33
---

# `not ok - graphical.target is active` and …

**Symptom:** `not ok - graphical.target is active` and `not ok - systemd unit graph verifies (graphical.target)` on **every** installed-system run, on **every** desktop — including LUKS installs that pass end-to-end (measured: marlin:cosmic at 11.7s under greetd, marlin:kde at 12.4s under sddm, both `TUNAOS_LUKS_E2E_PASS`)

**Root cause:** Two different causes, same shape — an assertion that could never pass. (1) `e2e-runtime-checks.sh` runs from `tunaos-desktop-contract.service`, which is `WantedBy=graphical.target`, so it executes **inside that target's own startup transaction**; a target is not `active` until every unit wanting it has finished, so `is-active` reports `activating` there and structurally always will. **The obvious fix is a trap**: polling until `active` deadlocks — the target waits on this unit, the unit waits on the target — until `TimeoutStartSec=90` fires, adding a 90s stall to every boot. (2) `systemd-analyze verify --recursive-errors=yes` returns non-zero when **any transitively reachable** unit warns, including upstream units we neither ship nor can fix; measured on a dev host, `flatpak-appstream-refresh.service:7: Unknown key 'ExecCondition'` alone is enough

**Fix:** (1) Assert `ActiveState` is one of `active`/`activating`/`reloading` — healthy *including* the in-transaction case — and add `systemctl get-default == graphical.target`, which is the stable half of the original intent because unlike `ActiveState` it does not depend on when in the boot you ask. Verified the predicate still fails `inactive`, `failed`, `deactivating` and empty, so it was not merely softened into always passing. (2) Gate on `--recursive-errors=no` (our unit, which is what the assertion claims) and keep the transitive sweep as **information**, printed rather than discarded into `/dev/null`. **The rule this shares with rows 27 and 29:** an assertion that always says the same thing cannot report a regression, so a permanently-red check is not a known-issue — it is a dead gate
