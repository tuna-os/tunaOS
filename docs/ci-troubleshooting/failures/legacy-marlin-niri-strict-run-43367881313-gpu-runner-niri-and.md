---
symptom: "marlin-niri strict run 43367881313 (GPU runner): niri and waybar start, frame 0 says `Created a default config file at \"/home/liveuser/.config/niri/config.kdl\"`, and the installer never appears in 41 frames ([#4547](https://github.com/tuna-os/tunaOS/issues/4547))"
area: "installer"
---

# marlin-niri strict run 43367881313 (GPU runner): niri and waybar start, frame 0 says …

**Symptom:** marlin-niri strict run 43367881313 (GPU runner): niri and waybar start, frame 0 says `Created a default config file at "/home/liveuser/.config/niri/config.kdl"`, and the installer never appears in 41 frames ([#4547](https://github.com/tuna-os/tunaOS/issues/4547))

**Measured cause:** niri loads `~/.config/niri/config.kdl`, then `/etc/niri/config.kdl`, never `/usr/share/niri/config.kdl`. Arch's niri package ships no `/etc/skel` copy, so liveuser had no config. `desktop-niri.sh` appended the installer line to `/usr/share` only, and niri wrote its built-in default into the home directory and ran that.

**Fix:** `desktop-niri.sh` seeds liveuser's config from `/etc/niri` or `/usr/share/niri` when the home has none, then appends the installer line. Test `tests/test_niri_live_session_launches_the_installer_without_a_skel_config.py`. The live overlay needs a rebuild (`live-overlay.yml`).
