---
symptom: "The installer could not read the system image on this computer"
area: "installer"
---

# "The installer could not read the system image on this computer"

**Symptom:** The installer could not read the system image on this computer ([#6612](https://github.com/tuna-os/tunaOS/issues/6612)). The `Installer Rune XFCE` lane (run 53036965382) confirms "Erase everything", then the installer shows that text on a `tacklebox build` ISO and "Your disk was not changed". The run's `rune-installer.log` has no fisherman line.

**Cause, read from the source, not from that run's log:** this is fisherman's `local_source_unavailable`. `customize-live.sh` writes `/etc/bootc-installer/live-iso-mode` on every live ISO. With the marker, fisherman's `resolveMediaInput` requires `media-input.json`, which `tacklebox build` does not write (see row 178). It refuses before it looks at any image or store.

**Why the log said nothing:** the Rune frontend writes fisherman's output to `$XDG_STATE_HOME/tuna-installer/install.log` (in the Flatpak, `~/.var/app/<app>/.local/state/`). `rune_walk.py` read `cache/bootc-installer/*.log`.

**Fix:** `rune_walk.py` removes the marker when there is no receipt, as `iso-e2e.sh` does for its install. It collects `install.log`, and after a failure also the `guest-*.log` files.

**Measured with the fix:** [run 53070447790](https://github.com/tuna-os/tunaOS/actions/runs/53070447790) passed for `bonito:xfce` on amd64: the Rune installer finished the install and the installed disk booted to the login screen.

**Still open:** the lane does not prove that the ISO installs with the marker in place. The same refusal is expected from any frontend on an ISO that has the marker and no receipt; no run has measured that on user-built media.
