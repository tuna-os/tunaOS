---
symptom: "bonito-kde strict first boot: `greeter does not offer the GUI-created account` on both legs; the screen shows \"Welcome to Plasma Desktop / Begin Setup\" (iso-builder run 43894673694)"
area: "installer"
---

# bonito-kde strict first boot: `greeter does not offer the GUI-created account` on both …

**Symptom:** bonito-kde strict first boot: `greeter does not offer the GUI-created account` on both legs; the screen shows "Welcome to Plasma Desktop / Begin Setup" (iso-builder run 43894673694)

**Measured cause:** Fedora 44 ships `plasma-setup.service`, KDE's first-run wizard, which autologs in as its own `plasma-setup` user to create the first account. The TunaOS installer had already created it.

**Fix:** `configure-desktop-runtime.sh` (Ubuntu) and `install-desktop.sh` (dnf, pacman, zypper, emerge) mask `plasma-setup.service` on KDE images. The first fix covered only Ubuntu, so bonito-kde (run 43940117929) still booted into the wizard.
