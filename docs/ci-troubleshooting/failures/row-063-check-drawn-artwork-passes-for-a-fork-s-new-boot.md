---
symptom: "`check-drawn-artwork` passes for a fork's new boot splash, but the image boots the TunaOS one (or a blank splash)"
area: "fork"
legacy_row: 63
---

# `check-drawn-artwork` passes for a fork's new boot splash, but the image boots the TunaOS …

**Symptom:** `check-drawn-artwork` passes for a fork's new boot splash, but the image boots the TunaOS one (or a blank splash)

**Root cause:** `cp -r themes/tunaos themes/acmeos` plus renaming the two files leaves `acmeos.plymouth` with `ImageDir=/usr/share/plymouth/themes/tunaos` and `ScriptFile=.../tunaos/tunaos.script`; the check only tested that the two files exist. Measured on the Acme OS fork walk-through

**Fix:** `check-drawn-artwork` now compares `ImageDir` and `ScriptFile` with the theme's own folder, and checks each wallpaper starts with the JPEG signature. Edit the descriptor after copying a theme
