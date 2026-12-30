---
symptom: "`snapper:gnome` first-boot-setup and desktop-status fail with `the screen is blank after the login` on both lanes, image-installer run 50945174477 ([#5661](https://github.com/tuna-os/tunaOS/issues/5661))"
area: "installer"
legacy_row: 193
---

# `snapper:gnome` first-boot-setup and desktop-status fail with …

**Symptom:** `snapper:gnome` first-boot-setup and desktop-status fail with `the screen is blank after the login` on both lanes, image-installer run 50945174477 ([#5661](https://github.com/tuna-os/tunaOS/issues/5661))

**Measured cause:** The installed system had no account: gnome-setup skipped the `user` page (row 173, measured in run 51308820651). The greeter timing does not explain the missing account. It is a separate risk: stage 5 typed the login a fixed 40 s after SSH answered, but on the first boot of run 48900317732 snapd still loaded AppArmor profiles and no greeter existed after 120 s. The password then goes to a black console.

**Fix:** On `snapper:` cells `wait_for_greeter` in `scripts/installer-e2e/run_e2e.py` waits up to 900 s for a session on seat0, and stage 5 fails without typing when none appears. `greeter-wait` in the stage record holds the seconds. The `<lane> first-boot-setup diagnosis` annotation shows the state of snapd, GDM and the account. The wait alone is not enough: run 51070249252 had it and still had no user session on either lane, with a picture that was not blank. The fix for the account is in row 173. The login is proven by scheduled `image-installer` run 52116840296: first-boot-setup and desktop-status pass on cdrom and usb. Stage 5 now types nothing into a first-boot wizard (a `gnome-initial-setup` session on seat0) and fails with its name. For a wizard or a login without a session, `login-summary` in the stage record holds the seat0 sessions, the account, the GDM settings and the last GDM and PAM lines. Read it in the `<lane> first-boot-setup login` annotation, or below the stage in the `Lane verdicts` step. Tests: `tests/regressions/test_issue_5661_login_waits_for_the_greeter.py`, `tests/regressions/test_issue_5661_login_failure_names_its_cause.py`.
