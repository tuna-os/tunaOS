---
symptom: "The arm64 boot probe reports `\"contract_marker\": \"absent\"` for `marlin:tuna` while `\"login\": true` and `\"result\": \"pass\"` ([run 51691671265](https://github.com/tuna-os/tunaos/actions/runs/51691671265), digest `sha256:e76befe4…de`, TCG, [#5425](https://github.com/tuna-os/tunaos/issues/5425))"
area: "boot"
legacy_row: 280
---

# The arm64 boot probe reports `"contract_marker": "absent"` for `marlin:tuna` while …

**Symptom:** The arm64 boot probe reports `"contract_marker": "absent"` for `marlin:tuna` while `"login": true` and `"result": "pass"` ([run 51691671265](https://github.com/tuna-os/tunaos/actions/runs/51691671265), digest `sha256:e76befe4…de`, TCG, [#5425](https://github.com/tuna-os/tunaos/issues/5425))

**Measured cause:** The display manager did not fail: `[313.7] Started GNOME Display Manager.` The contract unit ran out of its `TimeoutStartSec=90`: `[313.8] Starting Verify TunaOS tuna desktop experience...`, `[403.9] tuna-shell-host 1.0.0-beta.4`, `[403.9] tunaos-desktop-contract.service: start operation timed out. Terminating.`, `Consumed 1min 2.073s CPU time over 1min 30.230s wall clock time`. No OK or FAIL marker was printed. The script was still in its `--version` checks of the tuna binaries. gnome on the same run finished in 50.6 s. Why the tuna checks are this slow under emulation is unknown, and so is whether the rest of the contract passes

**Fix:** `install-desktop.sh` gives the unit `TimeoutStartSec=300` and `Wants=display-manager.service` (the latter only so that a failed display manager is reported; it did not cause this). Test: `tests/regressions/test_issue_5425_desktop_contract_unit.py`. Unproven until a probe run on a rebuilt image
