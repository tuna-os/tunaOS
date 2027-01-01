---
symptom: "On a niri image Super+T, Super+D or Super+Alt+L does nothing, and no log says why"
area: "desktop"
legacy_row: 269
---

# On a niri image Super+T, Super+D or Super+Alt+L does nothing, and no log says why

**Symptom:** On a niri image Super+T, Super+D or Super+Alt+L does nothing, and no log says why

**Measured cause:** `/etc/niri/config.kdl` was niri's default, which starts `alacritty`, `fuzzel` and `swaylock`. The published `albacore`, `yellowfin`, `skipjack` and `marlin` images had no terminal at all, and `wolffish` had none of the three programs (contents of the published images, [run 51729036262](https://github.com/tuna-os/tunaOS/actions/runs/51729036262)). niri ignores a `spawn` of an absent program

**Fix:** On an image with DMS, `niri-system-config.sh` puts `dms-binds.kdl` in place of those keys and picks a terminal that the image has. `verify-branding-niri.sh` fails the build when the config starts a program that is not on the image, or when `niri validate` rejects the config
