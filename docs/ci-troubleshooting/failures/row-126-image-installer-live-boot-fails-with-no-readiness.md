---
symptom: "Image installer `live-boot` fails with `no readiness stamp below $XDG_RUNTIME_DIR`, and `loginctl` shows `sddm`, `Debian-gdm` or `gdm-greeter` on seat0 (flounder:kde, flounder:tuna, flounder-sid:{gnome,kde,tuna}, sailfin:{gnome,kde}; run 46703632252). The screenshot shows the greeter with \"Live User\" ([#5288](https://github.com/tuna-os/tunaOS/issues/5288))"
area: "installer"
legacy_row: 126
---

# Image installer `live-boot` fails with `no readiness stamp below $XDG_RUNTIME_DIR`, and …

**Symptom:** Image installer `live-boot` fails with `no readiness stamp below $XDG_RUNTIME_DIR`, and `loginctl` shows `sddm`, `Debian-gdm` or `gdm-greeter` on seat0 (flounder:kde, flounder:tuna, flounder-sid:{gnome,kde,tuna}, sailfin:{gnome,kde}; run 46703632252). The screenshot shows the greeter with "Live User" ([#5288](https://github.com/tuna-os/tunaOS/issues/5288))

**Measured cause:** `medium-live-setup` wrote the autologin to files that these display managers do not read. Debian `gdm3` reads only `/etc/gdm3/daemon.conf`, the path compiled into the binary. Debian `sddm` ships no `/etc/sddm.conf` and no `/etc/sddm.conf.d`, so the script wrote no drop-in. On openSUSE, gdm and sddm read `DISPLAYMANAGER_AUTOLOGIN` from `/etc/sysconfig/displaymanager` first, and the empty value switches autologin off (row 82 has the ISO case)

**Fix:** `medium-live-setup` writes the config path that the gdm binary contains, writes the SDDM and plasmalogin drop-ins when the program exists, and sets `DISPLAYMANAGER_AUTOLOGIN="liveuser"` in the live overlay. `tests/regressions/test_issue_5288_*.py` runs the setup on the measured layouts. **To find the file a GDM reads, run `grep -a /etc/gdm` on the binary**
