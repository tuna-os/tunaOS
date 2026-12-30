---
symptom: "Icefish XFCE shows the stock XFCE wallpaper (the mouse) in the session, and the GNOME, Tuna and XFCE login screens show the NixOS logo (Build Icefish run 51101727570, [#6053](https://github.com/tuna-os/tunaOS/issues/6053))"
area: "desktop"
legacy_row: 291
---

# Icefish XFCE shows the stock XFCE wallpaper (the mouse) in the session, and the GNOME …

**Symptom:** Icefish XFCE shows the stock XFCE wallpaper (the mouse) in the session, and the GNOME, Tuna and XFCE login screens show the NixOS logo (Build Icefish run 51101727570, [#6053](https://github.com/tuna-os/tunaOS/issues/6053))

**Measured cause:** NixOS defaults, read from the pinned nixpkgs: xfdesktop compiles in `xfce-x.svg` and has no per-monitor wildcard key; `gdm` sets `org.gnome.login-screen logo` to the snowflake with a schema override; LightDM's default `background` is a picture with the NixOS logo

**Fix:** Build xfdesktop with `--with-default-backdrop-filename`, set the GDM logo in the gdm dconf database and `lightdm.background` to the brand wallpaper (`icefish/modules/desktops/{xfce,gnome}.nix`). Proven in Build Icefish run 51851236960: `xfce-session.png` shows the brand wallpaper, `published-xfce.png` the brand wallpaper behind LightDM, `published-gnome.png` and `published-tuna.png` the TunaOS logo on GDM; no NixOS logo in any
