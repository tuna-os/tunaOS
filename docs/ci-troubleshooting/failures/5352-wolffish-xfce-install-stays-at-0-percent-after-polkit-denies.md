---
symptom: "The `wolffish:xfce` installer stays on Installing Wolffish at 0% and the harness reports stuck on progress ([#5352](https://github.com/tuna-os/tunaOS/issues/5352))"
area: "installer"
---

# The `wolffish:xfce` installer stays at 0% because the install never started

**Symptom:** The `wolffish:xfce` installer stays on Installing Wolffish at 0% and the harness reports stuck on progress ([#5352](https://github.com/tuna-os/tunaOS/issues/5352))

Image installer run 52962383785 (amd64) failed the `install` stage on USB and CD: `timed out waiting for ['passphrase', 'complete', 'recovery-key'], stuck on progress`. The screen shows "Installing Wolffish…", 0%, an empty log box and no error. The artifact is `image-installer-wolffish-xfce`. It names no image digest.

**Measured cause (partly unknown):** The install failed to start. It was not slow, and the harness read the page correctly.

- In both lanes, fishermand logged nine `msg="target configured"` lines and then, at the Install press, `msg="polkit denied" action=io.tunaos.Fisherman.ConfigureTarget uid=1000` (USB 12:55:25, CD 12:34:12). No install line follows.
- 15 minutes later `vda` had no partition, systemd had no job and `fishermand.service` was active.
- The frontend (`tuna-os/installer`, XFCE, `SOURCE_COMMIT` `ee70bb51` in `installer-medium/frontends/xfce/pin.env`) stayed on the progress page and showed no error.

**Unknown:** why polkit denied this call after it allowed the nine before it. `50-tunaos-medium-live.rules` allows `liveuser` in an active, local session on a `tunaos.live` boot. The records have no session state at all. xfwl4 logged `Failed to find cursor for name default` about 40 times a second, and those lines filled the journal and frontend sections.

Also unexplained, in both lanes: after the first Install press of the walk, SSH refused 20 polls in a row, and then the installer was on its first page again. The walk then ran a second time. The fishermand journal has no line from the first walk.

**Fix:** The install is not fixed. `scripts/installer-e2e/guest_checks.py` now keeps the evidence that was missing: it drops the cursor line from the journal and frontend sections, reads the whole boot's journal, and adds a `session` section (the logind sessions, the active session and the cgroup of the frontend). The next run must show which of the rule's conditions failed. That the frontend hides a denied call needs a change in `tuna-os/installer`.
