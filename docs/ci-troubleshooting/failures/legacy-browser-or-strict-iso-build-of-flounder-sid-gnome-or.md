---
symptom: "Browser or strict ISO build of `flounder-sid:gnome` or `bonito-rawhide:gnome` fails with `live-source receipt: no verified live overlay was applied` although `live-overlay.yml` succeeded for the cell ([#4497](https://github.com/tuna-os/tunaOS/issues/4497))"
area: "installer"
---

# Browser or strict ISO build of `flounder-sid:gnome` or `bonito-rawhide:gnome` fails with …

**Symptom:** Browser or strict ISO build of `flounder-sid:gnome` or `bonito-rawhide:gnome` fails with `live-source receipt: no verified live overlay was applied` although `live-overlay.yml` succeeded for the cell ([#4497](https://github.com/tuna-os/tunaOS/issues/4497))

**Measured cause:** tacklebox looks the overlay up as `live-overlay:<repo>-<tag>` of the image it builds (`purefs.LiveOverlayRef`), and the browser builds the published image (`tuna-os/flounder:gnome-sid`). The workflow published `live-overlay:<variant>-<flavor>`, so `live-overlay:flounder-sid-gnome` was correctly bound (`base-digest` `sha256:13f23283…`, flounder:gnome-sid's amd64 manifest) while `live-overlay:flounder-gnome-sid` was `manifest unknown`. A missing optional overlay is `absent`, and the live-source receipt refuses that. Variants without `publish_name`/`tag_suffix` were unaffected: the two names coincide.

**Fix:** `publish-compatible-index` pushes `live-overlay:${image/:/-}`, the `<name>-<tag>` of the matrix row's published image, and the matrix status checks that tag. Re-run `live-overlay.yml` for the cell to publish it. Check with `skopeo inspect --raw docker://ghcr.io/tuna-os/live-overlay:flounder-gnome-sid`.
