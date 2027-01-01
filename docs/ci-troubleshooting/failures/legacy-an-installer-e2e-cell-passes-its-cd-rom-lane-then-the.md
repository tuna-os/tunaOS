---
symptom: "An installer e2e cell passes its CD-ROM lane, then the runner reports `Free space left: 0 MB` during the USB install and the job dies (brussels:xfce, nightly run 47538228973)."
area: "installer"
---

# An installer e2e cell passes its CD-ROM lane, then the runner reports …

**Symptom:** An installer e2e cell passes its CD-ROM lane, then the runner reports `Free space left: 0 MB` during the USB install and the job dies (brussels:xfce, nightly run 47538228973).

**Measured cause:** `scripts/installer-e2e/run_e2e.py` kept each lane's `target-<boot>.qcow2` until the job ended. After the CD-ROM lane, that disk holds the installed system and the stage 7 candidate. It shares the 145 GB root with the medium, its chunks and the container store.

**Fix:** `run_cell` deletes a lane's target disk as soon as the lane returns, after its evidence is written ([#5540](https://github.com/tuna-os/tunaOS/pull/5540)). `test_a_finished_lane_frees_its_target_disk_before_the_next_lane` in `tests/test_installer_e2e_harness.py` holds it. If a new stage reads the disk after the lane, keep that read inside `run_boot`.
