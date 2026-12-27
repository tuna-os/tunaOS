---
symptom: "`hummingbird:tuna` boots its live medium to GNOME Initial Setup, not to the installer: no `liveuser` exists (run 46223999008). The journal has `pam_sss.so` errors"
area: "installer"
legacy_row: 103
---

# `hummingbird:tuna` boots its live medium to GNOME Initial Setup, not to the installer: no …

**Symptom:** `hummingbird:tuna` boots its live medium to GNOME Initial Setup, not to the installer: no `liveuser` exists (run 46223999008). The journal has `pam_sss.so` errors

**Measured cause:** `pam_sss` is noise. The `wants` links that the live layer writes under `/etc/systemd/system/` never reach the booted `/etc` on this base, so every live unit stays disabled

**Fix:** tunaOS#5186 links the live units under `/usr/lib/systemd/system/*.wants`. Stages 1 to 3 pass after it (run 46235546660)
