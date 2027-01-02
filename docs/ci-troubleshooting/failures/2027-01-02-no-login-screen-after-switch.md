---
symptom: "no login screen after bootc switch"
area: "boot"
---

# The old desktop's login screen link survives the switch

Search terms: black screen, no login screen after bootc switch, migration from
another desktop.

**Symptom:** Ohio `aurora-experimental` on an Apple Silicon Mac that came from
Aurora started the system and never showed a login screen. The boot theme was
still Aurora's, so the old `/etc` was in use.

**Cause:** `/etc/systemd/system/display-manager.service` is what starts a login
screen. A switch keeps it when it is a local change, and a move from a
package-based system always keeps it. Aurora's names `plasmalogin.service`,
which a GNOME or Tuna image does not have. Ohio enables GDM through that link only, so
nothing starts. TunaOS images also enable theirs in `graphical.target.wants`. The Mac's link
itself was not read, so this is the likely cause there, not a measured one.

**Fix:** `system_files/usr/lib/systemd/system-generators/tunaos-login-screen`
starts the image's own login screen when the link is broken. See
[DESKTOP-SWITCH.md](../../DESKTOP-SWITCH.md). Test:
`.github/workflows/desktop-switch-vm.yml`.
