---
symptom: "Bonito XFCE strict install never reaches the done page: frames go from `Installing your apps...` to QEMU's `Display output is not active.` and the walkthrough ends `XFCE GUI deadline exceeded` with `completed=false` on both legs (iso-builder run [42920319273](https://github.com/tuna-os/iso-builder/actions/runs/42920319273), frames 35→36)"
area: "installer"
---

# Bonito XFCE strict install never reaches the done page: frames go from …

**Symptom:** Bonito XFCE strict install never reaches the done page: frames go from `Installing your apps...` to QEMU's `Display output is not active.` and the walkthrough ends `XFCE GUI deadline exceeded` with `completed=false` on both legs (iso-builder run [42920319273](https://github.com/tuna-os/iso-builder/actions/runs/42920319273), frames 35→36)

**Measured cause:** The live session blanked the screen during the install. `desktop-xfce.sh` disabled only xfce4-screensaver. The X server's own screen saver (10 minutes) and xfce4-power-manager's DPMS timers both still blank an idle session, and an install takes longer than that.

**Fix:** LightDM starts X with `xserver-command=X -s 0 -dpms`, and `desktop-xfce.sh` writes an `xfce4-power-manager` channel with DPMS and blanking off. `tests/test_live_xfce_lightdm_autologin.py::test_live_media_never_blanks_the_installer` checks both.
