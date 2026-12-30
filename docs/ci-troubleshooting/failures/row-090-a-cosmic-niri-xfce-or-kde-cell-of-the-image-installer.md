---
symptom: "A cosmic, niri, xfce or kde cell of the image installer does not build: `install-frontend: cosmic: contract violation: autostart Exec does not use /usr/libexec/medium-live-installer`, or `frontend[niri]: error: no niri config.kdl under /stage/etc or /stage/usr`. A medium made without the dispatcher boots to the greeter and stops"
area: "installer"
legacy_row: 90
---

# A cosmic, niri, xfce or kde cell of the image installer does not build …

**Symptom:** A cosmic, niri, xfce or kde cell of the image installer does not build: `install-frontend: cosmic: contract violation: autostart Exec does not use /usr/libexec/medium-live-installer`, or `frontend[niri]: error: no niri config.kdl under /stage/etc or /stage/usr`. A medium made without the dispatcher boots to the greeter and stops

**Root cause:** The native frontend scripts wrote `Exec=sh -c "grep … && exec flatpak run …"`, no payload list and no stamp declaration, so `install-frontend.sh` refused them. The niri script looked for the image's `config.kdl` in the payload stage, a Fedora scratch tree that never holds it. Nothing wrote a greeter autologin: `medium-live-setup` knows GDM and SDDM only. Measured 2026-11-25 on the published images: `bonito:cosmic` starts `cosmic-greeter.service` (`greetd --config /etc/greetd/cosmic-greeter.toml`, `greetd.service` disabled), `bonito:niri` starts `greetd.service` with dms-greeter, `bonito:xfce` starts `lightdm.service`

**Fix:** `frontends/live-session.sh` writes the launcher entry, the `native` stamp and the payload list. Each of `frontends/{cosmic,niri,xfce}/live-setup` is a boot hook: it reads the unit behind `display-manager.service`, writes the autologin into the file that unit reads, and fails on a display manager it does not know. `tests/bats/test-installer-medium-frontends.bats` runs the hooks on roots laid out as those three images.
