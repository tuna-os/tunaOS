---
symptom: "A system installed from the KDE, COSMIC or Niri frontend has `LANG=C.UTF-8` and no keymap after a click-through with no region picked, while the live session has both ([#5983](https://github.com/tuna-os/tunaOS/issues/5983), [installer#651](https://github.com/tuna-os/installer/issues/651))"
area: "installer"
---

# A system installed from the KDE, COSMIC or Niri frontend has `LANG=C.UTF-8` and no keymap …

**Symptom:** A system installed from the KDE, COSMIC or Niri frontend has `LANG=C.UTF-8` and no keymap after a click-through with no region picked, while the live session has both ([#5983](https://github.com/tuna-os/tunaOS/issues/5983), [installer#651](https://github.com/tuna-os/installer/issues/651))

**Measured cause:** These frontends call `io.tunaos.Fisherman.ConfigureTarget`, which has no `copyLocale`. KDE and COSMIC sent no region by default. Niri sent `localectl`'s literal `(unset)` as the keymap, and `fishermand` refuses the whole call for one bad field, so the language was lost too

**Fix:** installer#653 sends the live session's values. The `kde`, `cosmic` and `niri` `pin.env` files name a build that has it (`f8b89f12`). To see whether a bundle has it, search the KDE or COSMIC binary for `X11 Layout`. The `localectl` records of both systems are in `<boot>-stages.json` (`live-boot` and `installed-system`). Measured in [run 51600864414](https://github.com/tuna-os/tunaOS/actions/runs/51600864414) (head `67ecf5767`), `cdrom` and `usb` lanes of `wolffish:niri`, `wolffish:cosmic`, `grouper:kde`, `grouper:cosmic` and `guppy:kde`: `LANG=en_US.UTF-8` on the live and the installed system in all ten lanes (language: **proven**). Each live session had `VC Keymap` and `X11 Layout` `(unset)`, and so had each installed system: a pass, with no keymap to carry over. The carry-over of a real keymap or of a language other than `en_US.UTF-8` is **not run**, and the time zone is **unproven** (not recorded). The e2e step of the two `wolffish`/`grouper` COSMIC cells failed for other reasons: on `wolffish:cosmic` the `unlock` stage failed, with the recovery-key page on "Loading the recovery key…"; on `grouper:cosmic` `installer-pages` was unverified (OCR did not read `/dev/vda`). Every run now prints these values as a notice and warns on a lost keymap (`evidence_checks.py`)
