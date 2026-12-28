---
symptom: "`flounder-sid:tuna` stops in `install-desktop.sh tuna` right after `flatpakrepo-pin.sh`, with `exit status 2` and no message ([run 51572276892](https://github.com/tuna-os/tunaOS/actions/runs/51572276892/job/159398680003))"
area: "desktop"
legacy_row: 255
---

# `flounder-sid:tuna` stops in `install-desktop.sh tuna` right after `flatpakrepo-pin.sh` …

**Symptom:** `flounder-sid:tuna` stops in `install-desktop.sh tuna` right after `flatpakrepo-pin.sh`, with `exit status 2` and no message ([run 51572276892](https://github.com/tuna-os/tunaOS/actions/runs/51572276892/job/159398680003))

**Measured cause:** Debian Sid lists `gpg-agent` only as a Recommends of `libgpgme45`, so a `--no-install-recommends` build can have `gpg` without it. gpg 2.4.9 then imports both FlatPark keys and exits 2, and the script hides stderr. Reproduced with `gpg --agent-program /nonexistent --import` (rc 2); with `--no-autostart` rc 0

**Fix:** `flatpakrepo-pin.sh` imports with `--no-autostart`; the fingerprint check is unchanged. `tests/bats/test_flatpak_remotes.bats` runs the pin with a gpg that has no agent
