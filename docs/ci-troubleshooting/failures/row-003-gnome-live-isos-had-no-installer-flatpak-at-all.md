---
symptom: "gnome live ISOs had **no** installer Flatpak at all"
area: "installer"
legacy_row: 3
---

# gnome live ISOs had no installer Flatpak at all

**Symptom:** gnome live ISOs had **no** installer Flatpak at all

**Root cause:** `customize-live.sh` set `INSTALLER_APP=""` for gnome — only kde/niri/cosmic/xfce get a TunaOS-branded fork

**Fix:** Ship upstream `org.bootcinstaller.Installer` for gnome, fetched as a release bundle + imported into a throwaway local ostree repo (mirrors `projectbluefin/dakota-iso`'s `install-flatpaks.sh`)
