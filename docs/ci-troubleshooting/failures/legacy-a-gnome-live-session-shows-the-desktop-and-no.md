---
symptom: "A GNOME live session shows the desktop and no installer window; the strict walkthrough says `GUI did not transition from unknown to welcome` (iso-builder runs 45551016957, 45610427879, 45610435040)"
area: "installer"
---

# A GNOME live session shows the desktop and no installer window; the strict walkthrough …

**Symptom:** A GNOME live session shows the desktop and no installer window; the strict walkthrough says `GUI did not transition from unknown to welcome` (iso-builder runs 45551016957, 45610427879, 45610435040)

**Measured cause:** `bootc-installer` exits at import with `KeyError: 'fallback_flatpaks'` (`defaults/image.py`, v2026.10.31-23e47c51). `/etc/bootc-installer/images.json` did not have that key from d62bdaf53 on. The same app opens with the key added.

**Fix:** `90-image-info.sh` writes `fallback_flatpaks`, `recipe_payload.py` adds it to older images, and `verify-installer-catalog.sh` fails a build without it. Run the pinned Flatpak with the image's `/etc/bootc-installer` to see a start failure.
