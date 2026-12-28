---
symptom: "On `marlin:tuna` the live installer shows \"No Usable Disks Detected\" after \"Install Now\" (run 46203844746). `serial-usb.log` has `Started System Install Tool`"
area: "installer"
legacy_row: 100
---

# On `marlin:tuna` the live installer shows "No Usable Disks Detected" after "Install Now" …

**Symptom:** On `marlin:tuna` the live installer shows "No Usable Disks Detected" after "Install Now" (run 46203844746). `serial-usb.log` has `Started System Install Tool`

**Measured cause:** Arch's systemd 260 and later ships and enables `systemd-sysinstall.socket` and `systemd-cryptenroll.socket` on the paths that `fishermand` serves. The native `systemd-sysinstall@` answers `ListCandidateDevices` with `MissingParameters`

**Fix:** tunaOS#5174: live drop-ins with `ConditionKernelCommandLine=!tunaos.live` on both sockets. `tests/test_installer_medium_live_session.py` pins them. Stages 2 and 3 pass after it (run 46211392105)
