---
symptom: "`yellowfin:niri` installer shows a grey screen after login (`5-login`, `6-desktop-status: the screen is blank`); `yellowfin:gnome` stage 7 says `no greeter appeared after 307 s; seat0 user: nobody` (#5394, run 51954301733)"
area: "installer"
---

# `yellowfin:niri` is a stale image; the `yellowfin:gnome` switch failure is unproven

**Symptom:** `yellowfin:niri` installer shows a grey screen after login (`5-login`, `6-desktop-status: the screen is blank`); `yellowfin:gnome` stage 7 says `no greeter appeared after 307 s; seat0 user: nobody` (#5394, run 51954301733)

**Measured cause, niri:** usb failed and cdrom passed. The published image predates the #5353 fix (`4f52f5d0d`). The installed guest has `IMAGE_VERSION=niri-b13dd95` (booted `sha256:15cfdf47a2fb12d257d1ba0e34ab64202098435e7b404768266740608e80038d`, published `sha256:e94057dcac642e38c178ce1825656075c5837b9970bd958ea6f4edbbb87e0935`), and its journal has `Job dms.service/start deleted to break ordering cycle starting with tunaos-dms-wallpaper.service/start`. `dms.service` stayed inactive.

**Measured cause, gnome:** not found (cdrom and usb). The candidate (`sha256:f1a9e5ef30d5f13c61c7c18ab59c2450b14822538607fbd6047832770d12e0c8`, kernel `6.12.0-295.el10`) booted and passed its branding contract on the serial console, and `7-failed` is a black console. The record has no `guest`, `login-diagnostics` or `blank-diagnosis`, so the run did not have the stage 7 collector (row 302).

**Fix:** niri needs no source change: publish `yellowfin:niri` again (a publish needs the owner's OK). For gnome, read the `guest` field of the next failed run.
