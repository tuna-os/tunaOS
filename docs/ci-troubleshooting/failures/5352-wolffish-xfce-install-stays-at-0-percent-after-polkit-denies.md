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
- The frontend (`tuna-os/installer`, XFCE, `SOURCE_COMMIT` `ee70bb51` in the XFCE `pin.env` of that time, removed by `3bc917d1a`) stayed on the progress page and showed no error.

**Unknown:** why polkit denied this call after it allowed the nine before it. `50-tunaos-medium-live.rules` allows `liveuser` in an active, local session on a `tunaos.live` boot. The records have no session state at all. xfwl4 logged `Failed to find cursor for name default` about 40 times a second, and those lines filled the journal and frontend sections.

Also unexplained, in both lanes: after the first Install press of the walk, SSH refused 20 polls in a row, and then the installer was on its first page again. The walk then ran a second time. The fishermand journal has no line from the first walk.

**Fix:** The install is not fixed. `scripts/installer-e2e/guest_checks.py` now keeps the evidence that was missing: it drops the cursor line from the journal and frontend sections, reads the whole boot's journal, and adds a `session` section (the logind sessions, the active session and the cgroup of the frontend). The next run must show which of the rule's conditions failed. That the frontend hides a denied call needs a change in `tuna-os/installer`.

## Run 52987549899 (main at d844f0ea5)

**Symptom:** the same on USB and CD. `install` failed stuck on progress, `vda` had no partition, and fishermand logged `polkit denied` for `ConfigureTarget` (uid 1000) at the Install press of the second walk (USB 15:44:41, CD 15:23:26).

**Measured:**

- The `session` section: liveuser's desktop session `c1` was `Seat=seat0 Active=yes Remote=no Class=greeter`. The harness's SSH session was `Class=user Remote=yes` with no seat. The installer ran under `user@1000.service`, not in a session scope.
- After the first Install press (USB screen clock 15:40), SSH was refused for about 40 s, and by 15:43 the installer was on its first page. The guest's uptime shows no kernel reboot after 15:40. The user manager's audit session id was 43, so about 42 logins came before it.

**Cause of the denial (from the records and the sources of greetd 0.10.3 and systemd, not logged by polkit):** greetd started again in the same boot, found `/run/greetd.run`, skipped `initial_session` and ran `default_session`, which is of class `greeter`. logind prefers a `user` session as a user's display session, so the SSH login took that place. polkit uses it for a process outside a session scope, so `subject.local` was false. The other conditions of the rule (user, active, `tunaos.live`) do not depend on this.

**Fix:** `ml_greetd_user_class` in `installer-medium/frontends/live-greeter.sh` sets `XDG_SESSION_CLASS=user` with `pam_env` in `greetd-greeter`. The polkit rule is the same. Test: `tests/regressions/test_issue_5352_live_greetd_relogin_is_a_user_session.py`.

**Not fixed, cause unknown:** what restarted userspace after the first Install press. That press left the disk empty, and it can happen again. The `journal` tail did not reach back to it. `guest_checks.py` now records a `restarts` section (soft-reboot count, the time of `/run/greetd.run`, the stop lines of the whole boot). The install is unproven until a later run passes.

## Run 53036475043

**Symptom:** on USB and CD, `the install did not start after 25 steps; last page:` the account page ("Name this computer"). The tree dump lists "The passwords do not match.", but that label is hidden (`showing=False`).

**Measured:**

- Every account entry was empty (`usb-2-stopped.png`) and Next was off.
- This was the third pass of the walk. `polkit denied` is not in the records. In each lane, fishermand logged `install started` after the first and the second Install press. The next line was `+ fuser -km /dev/vda`, then SSH was refused and a new fishermand process started. The installer came back on its first page.

**Cause of the account page:** `walk_native` counted the typings of each entry by path and name for the whole walk. The installer that started again has the same paths, so on the third pass the walk did not type into the empty entries.

**Fix:** the count starts again after a page with no account entry, for every installer. This covers our installer on Rune, which the XFCE medium carries since `3bc917d1a`: it types each entry once per visit, and an entry that is only insensitive for a moment does not start a new visit. For the other installers, the keyboard retry also types only into the entry that has the focus, and replaces its text (ctrl-a); Rune has no such retry. Test: `tests/regressions/test_issue_5352_account_page_is_filled_after_an_installer_restart.py`.

Run 53036475043 used the earlier XFCE frontend, not the one on Rune. The Rune case is tested with a fake tree only and is not run on a medium.

**Not fixed:** userspace restarts at the Install press, so the walk can not reach the progress page. The order of the log lines points at `fuser -km /dev/vda` in fishermand: on a disk with no mounted file system, some `fuser` builds match the file system of the device node (`/dev`) and kill every process that uses it. This is not confirmed: the records do not say which `fuser` the medium has. The install and the installed session are unproven.
