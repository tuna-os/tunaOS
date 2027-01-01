---
symptom: "session runs, but its picture does not show the desktop"
area: "ci"
---

# Snapper: the session process runs, and the screen is empty

## Symptom

`boot gate: the <desktop> session runs, but its picture does not show the desktop`

`build-snapper.yml`, step "Boot gate". Before this check, the gate passed with
no panel on Pantheon and no wallpaper on Xfce and Pantheon (run 48433508870).

## Cause

The gate looked at processes only.

- Pantheon: `wingpanel` loads an indicator only when GIO gives its `.so` the
  type `application/x-sharedlib`. That needs the MIME cache, which snapcraft
  does not build for stage packages.
- Niri: it skips software EGL renderers, and the guest had no GPU, so it had no
  output (run 48401106450).
- Niri, with an output: the wallpaper was there and the bar was not (`panel
  0.0000`, run 53095169865). `waybar` stopped in the loader: "libpulsecommon-17.0.so:
  cannot open shared object file". `libpulse0` keeps that library in
  `/usr/lib/<triplet>/pulseaudio` and names the absolute path in its RUNPATH,
  which does not exist in a snap. niri drops the output of the programs it
  starts, so no log said so, and the library linter of snapcraft did not either.
- Niri, with the library: `waybar` ran and the bar was still not there (run
  53110503218), with "[waybar]: ERROR command:9 (SET_CLIENT_NAME) ... (Host is
  down)" again and again. PipeWire is down because AppArmor denies its lock
  file `/run/user/<uid>/pipewire-0.lock`: the `pipewire` interface of snapd
  allows `pipewire-0` only (#6044). `pipewire-pulse` then refuses each client,
  and the `pulseaudio` module of waybar 0.15 connects again without a pause
  and blocks the bar. The bar has no such module now.

## Fix

`snapper/session_gate.py` compares the picture with the wallpaper from the
config. Read `picture.txt` or the brightness map in the job log first: a low
`wallpaper` number is a black or covered screen, a low `panel` number is a
missing panel.

For Niri the guest has a virgl GPU (`virtio-vga-gl`). `-display egl-headless`
does not work on a hosted runner: "egl: no drm render node available".
`-display gtk,gl=on` on Xvfb does, with the software renderer of the host.

Do not append a section to the config of niri. It refuses a section that is
twice in one file ("duplicate node"). Use `include`.

Put the private library directories of a package on `LD_LIBRARY_PATH` of the
snap. `snapper/snap_libs.py` checks each built session snap and names the
library and the directory. To see why a program of the bar is missing, unpack
its packages under `/snap/x` in an `ubuntu:26.04` container, set the
environment of the recipe, and start it below a headless sway.

Give GTK 3 programs in a snap a PNG, not an SVG: `glycin-svg` does not get the
`LD_LIBRARY_PATH` of the snap and does not find librsvg.
