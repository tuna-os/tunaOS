---
symptom: "region canonical-mark: distance 28"
area: "desktop"
---

# GNOME Settings > About shows the Bluefin logo, and the greeter mark reads as wrong

## Symptom

`image-installer.yml` run 52655278304 (`yellowfin:gnome`, `main` 12db8d435), both
lanes, in `<boot>-visual-receipt.json`:

```
about:   region os-version does not say "10"; region canonical-mark: distance 28 ... exceeds 8
greeter: region canonical-lettermark: distance 29 ... exceeds 8
```

## Cause

- **About mark, image defect.** The frame shows the Bluefin wordmark.
  `gnome-control-center` 50.0-4.el10 does not read os-release `LOGO`: its binary
  holds `/usr/share/pixmaps/fedora-logo.png` and `system-logo-white.png` (dark).
  The GNOME stage of `Containerfile.el10` copies `/system_files/bluefin` of
  `projectbluefin/common`, which has Bluefin art at those paths.
- **About version, harness error.** The frame shows "Operating System: Yellowfin".
  `get_os_name()` in gnome-control-center 50 returns `PRETTY_NAME` when it is
  set, and `90-image-info.sh` sets it to the variant name. `VERSION_ID` is not
  on screen.
- **Greeter, harness error.** The frame shows the correct Yellowfin lettermark
  and account. The mark is at x 361-919, y 634-756 (native 558x122). The box
  `[0.3, 0.82, 0.4, 0.15]` was x 384-896, y 656-776 and cut it off.
- **About box, harness error.** The box was larger than the mark, and the asset
  was flattened on black, but the page is light. A correct mark would have failed.

## Fix

- `90-image-info.sh` installs `logos/<variant>.svg` over the compiled-in paths.
  GTK reads the format from the bytes, not the `.png` name.
- The greeter box now follows the lettermark's native size. The About box and
  both background colours follow GNOME 50.
- The unconditional `os-version` region is gone. Decided: `PRETTY_NAME` stays
  the variant name. About must show the installed `PRETTY_NAME`, which must name
  the variant of `tunaos.toml`. It must show `VERSION_ID` only when
  `PRETTY_NAME` carries it. Otherwise the receipt records the version as not
  asserted. `about_contract` in `scripts/install-checkpoints.py` holds the rule.
- The receipt's fixed `not-run` splash row is replaced by frames of the greeter
  restart, taken after the guest's `RESET` event. The initramfs check now falls
  back to `/usr/lib/modules/<kernel>/initramfs.img`; no VM run has measured it.

Qualification run 52942411227 (`main` fc6cb13a, `yellowfin:gnome-testing`,
class `modified-canary`) later passed About, greeter and splash on the CD-ROM and
USB lanes: About shows the yellowfin mark. It is not proof of a shipped image.
