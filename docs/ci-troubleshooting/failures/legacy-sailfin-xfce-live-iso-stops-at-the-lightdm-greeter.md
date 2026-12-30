---
symptom: "Sailfin XFCE live ISO stops at the LightDM greeter (`Live User`, password box); strict walkthrough reports `XFCE expected page not reached: Get started` on both legs (iso-builder runs 43429585998, 43439582829)"
area: "installer"
---

# Sailfin XFCE live ISO stops at the LightDM greeter (`Live User`, password box); strict …

**Symptom:** Sailfin XFCE live ISO stops at the LightDM greeter (`Live User`, password box); strict walkthrough reports `XFCE expected page not reached: Get started` on both legs (iso-builder runs 43429585998, 43439582829)

**Measured cause:** The autologin config is correct and `/usr/share/xsessions/xfce.desktop` exists. The sysrq task dump of run 43439582829 shows `lightdm`, `lightdm-gtk-greeter` and `Xorg.bin`, and no `xfce4-session`. Tumbleweed's `50-suse-defaults.conf` sets `session-wrapper=/usr/etc/X11/xdm/Xsession` and `session-setup-script=/usr/etc/X11/xdm/Xstartup`. `Containerfile.opensuse` moves `/usr/etc` to `/etc` and deletes it, so those scripts do not exist. The greeter paints because `/etc/lightdm/lightdm.conf` overrides `greeter-setup-script`. [INFERENCE] a password login on the installed system fails the same way.

**Fix:** `build_scripts/bootc/repoint-usr-etc.sh` runs after the `/usr/etc` removal in the desktop stage. It points each LightDM and SDDM vendor path at the `/etc` copy when that copy exists. Test `tests/test_sailfin_lightdm_runs_a_session_wrapper_that_exists.py`. Rebuild `sailfin:xfce` and its live overlay.
