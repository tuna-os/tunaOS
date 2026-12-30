---
symptom: "After the installer, the Pantheon login of `tester` returns to the greeter at once (`gurnard:pantheon`, run 46118111450). `lightdm.log` has `Session pid=2327: Exited with return value 0`, and `.xsession-errors` has `xrdb: Can't open display`"
area: "installer"
legacy_row: 97
---

# After the installer, the Pantheon login of `tester` returns to the greeter at once …

**Symptom:** After the installer, the Pantheon login of `tester` returns to the greeter at once (`gurnard:pantheon`, run 46118111450). `lightdm.log` has `Session pid=2327: Exited with return value 0`, and `.xsession-errors` has `xrdb: Can't open display`

**Measured cause:** The greeter package sets `user-session=pantheon-wayland` in `/usr/share/lightdm/lightdm.conf.d/40-io.elementary.greeter.conf`. That Wayland session ends at once in a VM with no GPU. The live autologin already named the X11 session

**Fix:** tunaOS#5147: the Pantheon frontend installs a LightDM drop-in with `user-session=pantheon`
