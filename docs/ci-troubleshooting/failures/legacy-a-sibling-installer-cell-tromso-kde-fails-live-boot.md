---
symptom: "A sibling installer cell (tromso:kde) fails live-boot with `no readiness stamp below $XDG_RUNTIME_DIR` while its serial log shows the installer app running; the stage's guest report says `$DBUS_SESSION_BUS_ADDRESS and $XDG_RUNTIME_DIR not defined` and `loginctl` lists no SSH session."
area: "installer"
---

# A sibling installer cell (tromso:kde) fails live-boot with …

**Symptom:** A sibling installer cell (tromso:kde) fails live-boot with `no readiness stamp below $XDG_RUNTIME_DIR` while its serial log shows the installer app running; the stage's guest report says `$DBUS_SESSION_BUS_ADDRESS and $XDG_RUNTIME_DIR not defined` and `loginctl` lists no SSH session.

**Measured cause:** The image's sshd registers no logind session, so the harness's SSH login had no `XDG_RUNTIME_DIR` and the stamp lookup read `/tuna-installer-ready` (run 48680910185).

**Fix:** The commands that read the runtime dir fall back to `/run/user/$(id -u)` ([#5680](https://github.com/tuna-os/tunaOS/pull/5680)).
