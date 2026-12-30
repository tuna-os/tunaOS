---
symptom: "Bonito XFCE live ISO stops at the LightDM greeter (`Live User`, `Log In`); strict walkthrough reports `XFCE expected page not reached: Get started` on both legs (iso-builder run [42897588043](https://github.com/tuna-os/iso-builder/actions/runs/42897588043))"
area: "installer"
---

# Bonito XFCE live ISO stops at the LightDM greeter (`Live User`, `Log In`); strict …

**Symptom:** Bonito XFCE live ISO stops at the LightDM greeter (`Live User`, `Log In`); strict walkthrough reports `XFCE expected page not reached: Get started` on both legs (iso-builder run [42897588043](https://github.com/tuna-os/iso-builder/actions/runs/42897588043))

**Measured cause:** `desktop-xfce.sh` set `autologin-user` but no `autologin-session`. LightDM then uses `user-session`, whose built-in default is `default`. The published `live-overlay:bonito-xfce` sets no session in `lightdm.conf` and ships only `/usr/share/xsessions/xfce.desktop`, so autologin finds no session.

**Fix:** `desktop-xfce.sh` writes `autologin-session=` with the XFCE session file that exists (`xfce_x11_session`), as `desktop-pantheon.sh` does.
