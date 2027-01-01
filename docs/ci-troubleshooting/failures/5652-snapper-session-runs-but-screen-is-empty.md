---
symptom: "boot gate: the session runs, but its picture does not show the desktop"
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
