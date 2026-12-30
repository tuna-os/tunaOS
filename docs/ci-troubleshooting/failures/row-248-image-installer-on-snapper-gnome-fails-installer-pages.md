---
symptom: "`image-installer` on `snapper:gnome` fails installer-pages with `the walk typed no username and no password`, although gnome-setup patch 0012 (the `user` page) is on main (run 51432517807, [#5661](https://github.com/tuna-os/tunaOS/issues/5661))"
area: "installer"
legacy_row: 248
---

# `image-installer` on `snapper:gnome` fails installer-pages with …

**Symptom:** `image-installer` on `snapper:gnome` fails installer-pages with `the walk typed no username and no password`, although gnome-setup patch 0012 (the `user` page) is on main (run 51432517807, [#5661](https://github.com/tuna-os/tunaOS/issues/5661))

**Measured cause:** The published image predates the patch. The Snapper image carries the installer payload itself (`live_payload = "image"`), and `image-installer.yml` only pulls the published image. The path filters of `build-snapper.yml` did not list `installer-medium/`, so the merge of the patch built no new image.

**Fix:** Both path filters of `build-snapper.yml` now list the `installer-medium/` inputs that the image uses. Rebuild the image before you test the cell again: a push to main that touches these paths does it. A `fisherman_ref` change in `tunaos.toml` still needs a manual dispatch. Test: `tests/regressions/test_issue_5661_snapper_rebuilds_on_payload_changes.py`. The account fix of row 173 is proven on a rebuilt image by scheduled `image-installer` run 52116840296: installer-pages, first-boot-setup and desktop-status pass on cdrom and usb.
