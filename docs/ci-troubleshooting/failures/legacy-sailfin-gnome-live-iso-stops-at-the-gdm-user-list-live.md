---
symptom: "Sailfin GNOME live ISO stops at the GDM user list (`Live User`, `Not listed?`); strict walkthrough reports `GUI did not transition from unknown to welcome` (iso-builder run 42318394138)"
area: "installer"
---

# Sailfin GNOME live ISO stops at the GDM user list (`Live User`, `Not listed?`); strict …

**Symptom:** Sailfin GNOME live ISO stops at the GDM user list (`Live User`, `Not listed?`); strict walkthrough reports `GUI did not transition from unknown to welcome` (iso-builder run 42318394138)

**Measured cause:** openSUSE's gdm carries `gdm-sysconfig-settings.patch`: `DISPLAYMANAGER_AUTOLOGIN` in `/etc/sysconfig/displaymanager` takes priority over `/etc/gdm/custom.conf`, and the shipped empty value switches autologin off.

**Fix:** `desktop-gnome.sh` also sets `DISPLAYMANAGER_AUTOLOGIN="liveuser"` in the live root when that sysconfig file exists. The installed image keeps the empty value, so GNOME Initial Setup still runs.
