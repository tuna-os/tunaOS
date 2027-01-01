# Frontend install assumptions

Each `installer-medium/frontends/<desktop>/install.sh ROOT` reads the contract
in `README.md` this way. Correct any line that is wrong.

- "Readiness stamp" is read as: the frontend writes
  `$XDG_RUNTIME_DIR/tuna-installer-ready` itself at runtime (docs/INSTALLER-FRONTENDS.md
  section 1). A stamp in the image would make check 2b pass always, so the script
  writes none.
- The autostart entry runs `/usr/libexec/medium-live-installer`. The launcher
  starts nothing unless `tunaos.live` is on the kernel command line. The
  installed copy keeps the program until the post-install hook removes it. That
  hook is not part of these scripts; the payload list names what it must remove.
- The Rune programs load the display, font and Vulkan libraries of the cell at
  run time. `check-glibc` does not see those. Only a live boot of the cell does.
- `install-frontend.sh` gives a plain scratch tree as ROOT. The files of the
  cell (greeter config, niri config) are not in it. The scripts write no such
  file. A boot hook writes them on a `tunaos.live` boot (`README.md`,
  "Greeter autologin").
- The display manager is read from the image at boot. It is never assumed
  from the name of the desktop. `bonito:cosmic` starts `cosmic-greeter.service`,
  which is greetd with its own config file; `bonito:xfce` starts LightDM. The
  adapter of the old ISO (`desktop-xfce.sh`) records greetd for the EL10 XFCE cells. An unknown display manager stops the hook.
- niri: the session can start the installer from the XDG autostart entry and
  from `spawn-at-startup`. No boot has shown which one runs, so both exist.
  With `--once` the launcher starts only one installer.
- KDE: `medium-live-setup` writes SDDM autologin with `Session=plasma`. It has
  no rule for `plasmalogin.service` and none for a session named
  `plasmawayland`. This change measured no KDE image.
