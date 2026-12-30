---
symptom: "An `Image installer` dispatch for a cell outside the seven promoted ones fails early. `Resolve baseline and candidate` reports `manifest unknown` for `bonito-rawhide:gnome-testing`, or the dispatcher prints `unknown desktop` for `gnome-hwe`, or a `cosmic-nvidia` run drives AT-SPI on a VGA display and finds no window"
area: "nvidia"
legacy_row: 89
---

# An `Image installer` dispatch for a cell outside the seven promoted ones fails early. …

**Symptom:** An `Image installer` dispatch for a cell outside the seven promoted ones fails early. `Resolve baseline and candidate` reports `manifest unknown` for `bonito-rawhide:gnome-testing`, or the dispatcher prints `unknown desktop` for `gnome-hwe`, or a `cosmic-nvidia` run drives AT-SPI on a VGA display and finds no window

**Root cause:** Four places took the whole flavor as the desktop, or the variant and flavor as the image: `matrix.py` (`input_for`, `gpu_for`), `bake-flatpaks.sh`, the dispatcher name, and the workflow baseline step. `bonito-rawhide` publishes as `bonito:gnome-rawhide`. Measured 2026-11-25: `ghcr.io/tuna-os/tromso:kde` answers HTTP 404 too, since that repository publishes `latest` and `nightly` only

**Fix:** `scripts/lib/installer_medium.py` resolves the desktop, frontend and image of every cell. The scripts and the workflow read it; `tests/bats/test-installer-medium.bats` runs the dry run of every supported cell. The `tromso:kde` tag is open: see `installer-medium/docs/retire-path.md`.
