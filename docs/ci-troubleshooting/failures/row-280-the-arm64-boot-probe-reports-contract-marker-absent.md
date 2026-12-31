---
symptom: "The arm64 boot probe reports `\"contract_marker\": \"absent\"` for `marlin:tuna` while `\"login\": true` and `\"result\": \"pass\"` ([run 51691671265](https://github.com/tuna-os/tunaos/actions/runs/51691671265), digest `sha256:e76befe4…de`, TCG, [#5425](https://github.com/tuna-os/tunaos/issues/5425))"
area: "boot"
legacy_row: 280
---

# The arm64 boot probe reports `"contract_marker": "absent"` for `marlin:tuna` while …

**Symptom:** The arm64 boot probe reports `"contract_marker": "absent"` for `marlin:tuna` while `"login": true` and `"result": "pass"` ([run 51691671265](https://github.com/tuna-os/tunaos/actions/runs/51691671265), digest `sha256:e76befe4…de`, TCG, [#5425](https://github.com/tuna-os/tunaos/issues/5425))

**Measured cause:** The display manager did not fail: `[313.7] Started GNOME Display Manager.` The contract unit ran out of its `TimeoutStartSec=90`: `[313.8] Starting Verify TunaOS tuna desktop experience...`, `[403.9] tuna-shell-host 1.0.0-beta.4`, `[403.9] tunaos-desktop-contract.service: start operation timed out. Terminating.`, `Consumed 1min 2.073s CPU time over 1min 30.230s wall clock time`. No OK or FAIL marker was printed. The script was still in its `--version` checks of the tuna binaries. gnome on the same run finished in 50.6 s. Why the tuna checks are this slow under emulation is unknown, and so is whether the rest of the contract passes

**Fix:** `install-desktop.sh` gives the unit `TimeoutStartSec=300` and `Wants=display-manager.service` (the latter only so that a failed display manager is reported; it did not cause this). Test: `tests/regressions/test_issue_5425_desktop_contract_unit.py`. Proven by [run 52745491733](https://github.com/tuna-os/tunaos/actions/runs/52745491733) on the rebuilt image `sha256:a9e5ff62cc99e6883a02f9fbf7f57ea811dcb09b9847d3a8d16bab822b4c2877`: `"contract_marker": "ok"`, `"login": true`, `"result": "pass"`, `"accel": "tcg"`. The contract unit took 61 s wall clock time (52 s CPU time) in that run. That is also under the old limit of 90 s, so the run does not show that this image needed the longer limit
