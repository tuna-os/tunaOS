---
symptom: "image-installer failed-job log tail shows only cleanup, no stage verdicts (run 50862565013, `snapper:gnome`, [#5661](https://github.com/tuna-os/tunaOS/issues/5661))"
area: "installer"
legacy_row: 183
---

# image-installer failed-job log tail shows only cleanup, no stage verdicts (run …

**Symptom:** image-installer failed-job log tail shows only cleanup, no stage verdicts (run 50862565013, `snapper:gnome`, [#5661](https://github.com/tuna-os/tunaOS/issues/5661))

**Measured cause:** Verdict block printed before later steps: `Show the evidence of a failed lane` runs in the middle of the `e2e` job, and the comparison and upload steps write after it.

**Fix:** A final `always()` `Lane verdicts` step runs `failed_lane_log.py --verdicts-only`, which prints one line for each stage. Keep it the last step of the job. Test: `tests/test_installer_failed_lane_log.py`.
