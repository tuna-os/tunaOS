---
symptom: "`image-installer.yml` is green, but `a11y` is `status: not run`, `pressed: false` and there is no `6-screen-reader` picture (#5127)"
area: "general"
---

# A green image-installer run records the screen reader as `not run` (#5127)

**Symptom:** `image-installer.yml` is green, but `a11y` is `status: not run`, `pressed: false` and there is no `6-screen-reader` picture (#5127)

Seen in run 52559969686 (`tromso:kde`): the job concluded success, and both
`usb-stages.json` and `cdrom-stages.json` hold that record.

**Cause.** The `a11y` record never changes the verdict. The harness reads the
installed system only after it pressed a screen reader control on the first
installer page. The KDE frontend (tuna-os/installer `f8b89f12`) has no such
control: page 1 shows only "Try Tromsø" and "Install now".

**Fix.** Not fixed. The KDE frontend needs the control; the AT-SPI walk looks
for a check box named "Screen reader" (`screen_reader_box` in
`scripts/installer-e2e/stage_walkers.py`). Until then, read `a11y.status` in the
stage JSON; do not take a green job as proof of this gate.
