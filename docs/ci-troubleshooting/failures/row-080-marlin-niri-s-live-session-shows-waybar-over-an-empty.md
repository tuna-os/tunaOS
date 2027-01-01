---
symptom: "marlin-niri's live session shows waybar over an empty desktop and no installer, even with the seeded config (iso-builder run 43548977235)"
area: "installer"
legacy_row: 80
---

# marlin-niri's live session shows waybar over an empty desktop and no installer, even with …

**Symptom:** marlin-niri's live session shows waybar over an empty desktop and no installer, even with the seeded config (iso-builder run 43548977235)

**Root cause:** The live-serial journal shows `niri: error loading config ... error parsing KDL ... config.kdl:42` on the shipped `/usr/share/niri/config.kdl` (copied to liveuser's home): `default-column-width { fixed 900 }` has no `;` before `}`, which niri's KDL 1 parser rejects. niri then runs its built-in default and never reads the `spawn-at-startup` installer line.

**Fix:** Drop the cosmetic Nautilus `window-rule` and the invalid top-level `preferred-scale` from the shipped config. Test: `tests/test_niri_shipped_config_is_valid_kdl.py`. The image and live overlay need a rebuild.
