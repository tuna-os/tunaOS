---
symptom: "Installed bonito-xfce: strict first boot logs in but never finds the XFCE panel; frames show GNOME Shell with `Welcome to Bonito` (iso-builder run [43187094834](https://github.com/tuna-os/iso-builder/actions/runs/43187094834), both legs)"
area: "installer"
---

# Installed bonito-xfce: strict first boot logs in but never finds the XFCE panel; frames …

**Symptom:** Installed bonito-xfce: strict first boot logs in but never finds the XFCE panel; frames show GNOME Shell with `Welcome to Bonito` (iso-builder run [43187094834](https://github.com/tuna-os/iso-builder/actions/runs/43187094834), both legs)

**Measured cause:** LightDM `user-session` defaults to `default`; the image ships a GNOME session as well, and that is the one LightDM opened. Only the live adapter named a session (`autologin-session`).

**Fix:** `xfce-greeter.sh` writes `/etc/lightdm/lightdm.conf.d/50-tunaos-xfce-session.conf` with `user-session=` set to the XFCE X11 session that exists.
