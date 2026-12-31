---
symptom: "EL10 XFCE installed boot: the greeter shows the account and `startxfce4 --wayland` in its command box. Login is accepted, then the greeter returns within a second. The journal has `session opened for user` and `session closed for user` 100 ms apart, with nothing from the session (yellowfin-xfce, GPU probe run 43783037763)"
area: "boot"
---

# EL10 XFCE installed boot: the greeter shows the account and `startxfce4 --wayland` in its …

**Symptom:** EL10 XFCE installed boot: the greeter shows the account and `startxfce4 --wayland` in its command box. Login is accepted, then the greeter returns within a second. The journal has `session opened for user` and `session closed for user` 100 ms apart, with nothing from the session (yellowfin-xfce, GPU probe run 43783037763)

**Measured cause:** The packaged `xfce-wayland.desktop` runs `startxfce4 --wayland` with no compositor. `startxfce4` then looks for labwc, which EL10 does not install, and exits at once. The live ISO always named `xfwl4` (`desktop-xfce.sh`), so only installed systems failed. gtkgreet copies the desktop file's `Exec` into `/etc/greetd/environments`.

**Fix:** `xfce-greeter.sh` rewrites the packaged entry to `startxfce4 --wayland xfwl4` when xfwl4 is installed. The fallback entry names the compositor too. `xfce_greetd_greeter_contract` fails the image build if the session list still offers the bare command.
