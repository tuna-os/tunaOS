---
symptom: "A browser or Media Writer build of `bonito:gnome-x13s` logs `no live overlay for tuna-os/bonito:gnome-x13s — plain baseline` and its ISO has no installer (tacklebox `purebuild`, 2026-11-25)"
area: "installer"
---

# A browser or Media Writer build of `bonito:gnome-x13s` logs …

**Symptom:** A browser or Media Writer build of `bonito:gnome-x13s` logs `no live overlay for tuna-os/bonito:gnome-x13s — plain baseline` and its ISO has no installer (tacklebox `purebuild`, 2026-11-25)

**Measured cause:** The flavor regex in `scripts/live-overlay-matrix.sh` did not list `x13s`, so Promote never dispatched an overlay for it.

**Fix:** The regex includes `x13s`. `tests/test_live_overlay_follows_promote.py` pins the cell.
