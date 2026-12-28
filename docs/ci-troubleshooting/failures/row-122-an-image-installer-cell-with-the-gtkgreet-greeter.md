---
symptom: "An image-installer cell with the gtkgreet greeter (`yellowfin:xfce`, `albacore:xfce`, `skipjack:xfce`) stops on gtkgreet's `Password:` page after the install. Stage 6 fails with `no session of the user on a seat`. `loginctl` shows only the greeter session. The journal has `PAM unable to dlopen(/usr/lib64/security/pam_fprintd.so)` and no `pam_unix(greetd:auth)` line (run 46775854481, usb-5-greeter.png and usb-5-login.png)"
area: "installer"
legacy_row: 122
---

# An image-installer cell with the gtkgreet greeter (`yellowfin:xfce`, `albacore:xfce` …

**Symptom:** An image-installer cell with the gtkgreet greeter (`yellowfin:xfce`, `albacore:xfce`, `skipjack:xfce`) stops on gtkgreet's `Password:` page after the install. Stage 6 fails with `no session of the user on a seat`. `loginctl` shows only the greeter session. The journal has `PAM unable to dlopen(/usr/lib64/security/pam_fprintd.so)` and no `pam_unix(greetd:auth)` line (run 46775854481, usb-5-greeter.png and usb-5-login.png)

**Measured cause:** The harness typed the password into the user name entry. gtkgreet has no user list and opens on `Username:`. Stage 5 selected a user only for GDM, DMS and a user list, and for other greeters it sent only the password and Enter. gtkgreet then asked PAM for the password of the user `tunae2epassword25`, and nothing typed it. The `pam_fprintd.so` line is noise: PAM ignores a module that does not load on a `sufficient` line

**Fix:** tunaOS#5280: `log_in_at_greeter` in `scripts/installer-e2e/run_e2e.py` reads the guest processes. When `gtkgreet` runs, it types `tester` and Enter, then the password. `tests/regressions/test_issue_5280_gtkgreet_login_types_the_user_name_first.py` drives a model of gtkgreet. The installed session still runs on a private D-Bus (`startxfce4 --wayland` adds `dbus-run-session`, tunaOS#5281)
