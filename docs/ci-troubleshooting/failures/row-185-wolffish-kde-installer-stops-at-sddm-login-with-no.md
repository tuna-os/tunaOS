---
symptom: "`wolffish:kde` installer stops at SDDM login with `no session of the user on a seat` and `sddm-helper exited with 3`; `/var/home/tester` does not exist and journal shows `user home folder does not exist` (run 48900317732, [#5394](https://github.com/tuna-os/tunaOS/issues/5394))"
area: "installer"
legacy_row: 185
---

# `wolffish:kde` installer stops at SDDM login with `no session of the user on a seat` and …

**Symptom:** `wolffish:kde` installer stops at SDDM login with `no session of the user on a seat` and `sddm-helper exited with 3`; `/var/home/tester` does not exist and journal shows `user home folder does not exist` (run 48900317732, [#5394](https://github.com/tuna-os/tunaOS/issues/5394))

**Root cause:** `fishermand` writes a `tmpfiles.d` rule `C /home/tester 0700 tester tester - /etc/skel`. Wolfi has no `/etc/skel` directory and KDE writes nothing there, so `systemd-tmpfiles` skips the `C` line with `ENOENT` and `/var/home/tester` never exists.

**Fix:** `build_scripts/bootc/ostree-layout.sh` creates `${R}/etc/skel`. Guarded by `tests/bats/test_bootc_ostree_layout.bats` and `tests/regressions/test_issue_5394_installer_grid_fixes.py`.
