---
symptom: "A BuildStream installer cell (ohio:tuna) installs and unlocks, then first-boot-setup is `unverified` with steps `atspi dump failed: rc=127 bash: line 1: runuser: command not found`, and desktop-status fails with only the `gnome-initial-setup` greeter session on the seat."
area: "installer"
---

# A BuildStream installer cell (ohio:tuna) installs and unlocks, then first-boot-setup is …

**Symptom:** A BuildStream installer cell (ohio:tuna) installs and unlocks, then first-boot-setup is `unverified` with steps `atspi dump failed: rc=127 bash: line 1: runuser: command not found`, and desktop-status fails with only the `gnome-initial-setup` greeter session on the seat.

**Measured cause:** freedesktop-sdk builds util-linux with `-Dbuild-runuser=disabled`, so the installed image has no `runuser`. The harness ran every command as the user with `runuser`, so it never reached the first-boot app (run 48678087627).

**Fix:** The harness runs those commands through `as_user`, which uses `runuser` where the image has it and `setpriv` otherwise ([#5680](https://github.com/tuna-os/tunaOS/pull/5680)).
