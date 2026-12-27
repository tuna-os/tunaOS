---
symptom: "An image-installer cell passes `desktop-status` although `*-6-desktop-status.png` shows the GDM login screen (`ohio:tuna`, both boot lanes, run 50838111534, [#6047](https://github.com/tuna-os/tunaOS/issues/6047))"
area: "installer"
legacy_row: 286
---

# An image-installer cell passes `desktop-status` although `*-6-desktop-status.png` shows …

**Symptom:** An image-installer cell passes `desktop-status` although `*-6-desktop-status.png` shows the GDM login screen (`ohio:tuna`, both boot lanes, run 50838111534, [#6047](https://github.com/tuna-os/tunaOS/issues/6047))

**Measured cause:** `loginctl` still listed the session of `tester` on seat0 (leader 3496), and a `gdm-greeter` session had started after it (leader 4964). Stage 6 only asked whether a session of `tester` existed. A greeter-class session alone is no fault: the `gnome-initial-setup` one stays listed behind a real desktop (`albacore:tuna`), and it starts before the login.

**Fix:** `login_screen` in `scripts/installer-e2e/run_e2e.py` fails stage 6 when a greeter session on a seat started after the session of `tester`. Why the greeter takes the seat on `ohio:tuna` is not known. Test: `test_stage_6_fails_when_a_greeter_started_after_the_user_session`.
