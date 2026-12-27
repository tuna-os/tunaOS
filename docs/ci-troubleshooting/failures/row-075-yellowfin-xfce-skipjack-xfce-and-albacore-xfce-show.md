---
symptom: "yellowfin-xfce, skipjack-xfce and albacore-xfce show only black frames on a hosted runner and the installer never appears; the live serial log ends with `TUNAOS_DESKTOP_CONTRACT_FAIL desktop=xfce ... greetd is the display manager but /etc/greetd/config.toml does not launch gtkgreet` (iso-builder runs 43429679278, 43430169078)"
area: "installer"
legacy_row: 75
---

# yellowfin-xfce, skipjack-xfce and albacore-xfce show only black frames on a hosted runner …

**Symptom:** yellowfin-xfce, skipjack-xfce and albacore-xfce show only black frames on a hosted runner and the installer never appears; the live serial log ends with `TUNAOS_DESKTOP_CONTRACT_FAIL desktop=xfce ... greetd is the display manager but /etc/greetd/config.toml does not launch gtkgreet` (iso-builder runs 43429679278, 43430169078)

**Root cause:** Two findings. (1) Measured: the live adapter writes its own greetd config (`[initial_session]` autologin into `startxfce4 --wayland xfwl4`), so the installed-system greeter contract read the live medium as stock agreety. (2) Not yet measured: why the live xfwl4 session paints nothing; the log held no compositor line. [INFERENCE] a Smithay compositor without virgl, as niri on hosted runners

**Fix:** The contract accepts a greetd config whose `[initial_session]` starts XFCE. The live adapter copies the `tunaos-live-session` journal and greetd's to the serial console at 60 s and 150 s (`TUNAOS_XFCE_SESSION_REPORT`), so the next run names the cause
