---
symptom: "An image-installer cell ends in a Python traceback, `subprocess.TimeoutExpired: Command '['ssh', ... 'python3 - dump installer']' timed out after 60 seconds`, after `atspi dump: ... Connection timed out during banner exchange`. The install screenshot shows \"Copying the installer image\" and the USB lane has no record (grouper:kde, guppy:gnome, guppy:kde in run 46703632252). Also: a KDE cell records `internal_error` and its `guest` field holds no fishermand line"
area: "installer"
legacy_row: 107
---

# An image-installer cell ends in a Python traceback …

**Symptom:** An image-installer cell ends in a Python traceback, `subprocess.TimeoutExpired: Command '['ssh', ... 'python3 - dump installer']' timed out after 60 seconds`, after `atspi dump: ... Connection timed out during banner exchange`. The install screenshot shows "Copying the installer image" and the USB lane has no record (grouper:kde, guppy:gnome, guppy:kde in run 46703632252). Also: a KDE cell records `internal_error` and its `guest` field holds no fishermand line

**Measured cause:** The guest stopped answering SSH during the `systemd-repart` copy. `dump()` caught only `ValueError` and `TypeError`, so the timeout ended the harness. Separately, `daemon_state()` kept the last 9000 characters of one capture, with the fishermand journal first, and Qt's `GetApplicationBusAddress` warnings filled the rest

**Fix:** `GuestAtspi` counts an ssh timeout or exit 255 as a miss and fails the stage after 600 s of misses only. `run_stages` turns any other `TimeoutExpired` into a failed stage. `daemon_state` caps each section, puts fishermand last, drops the Qt lines, and records guest pressure (`/proc/pressure/*`). Each miss logs the runner's load. Use those lines to find out if the guest or the host is starved ([#5285](https://github.com/tuna-os/tunaOS/issues/5285)). `tests/regressions/test_issue_5285_guest_ssh_stall_fails_the_stage_not_the_harness.py`
