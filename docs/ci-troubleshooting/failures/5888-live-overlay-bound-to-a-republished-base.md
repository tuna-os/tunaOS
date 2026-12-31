---
symptom: "Browser or strict ISO build fails with `live overlay base digest mismatch` long after the base image was republished, and no overlay rebuild follows ([#5888](https://github.com/tuna-os/tunaOS/issues/5888))"
area: "installer"
---

# A live overlay stays bound to a republished base

**Symptom:** Browser or strict ISO build fails with `live overlay base digest mismatch` long after the base image was republished, and no overlay rebuild follows ([#5888](https://github.com/tuna-os/tunaOS/issues/5888))

iso-builder run 50549295477 (guppy-gnome) failed with `live overlay base digest mismatch: overlay built against sha256:921950c2…, selected base is sha256:f9878e87…`.

**Measured cause:** the overlay is rebound by the dispatch that follows a promotion (`scripts/dispatch-live-overlay.sh`, `scripts/rebind-promoted-overlays.sh`) and by the weekly run. Nothing compared the published overlay with its base afterwards, so a base that moved without a successful rebuild left the overlay refused until the weekly run.

**Fix:** every six hours `live-overlay.yml` runs `scripts/live_overlay_installer_pin.py --stale`, which rebuilds each cell whose `org.tunaos.live-overlay.base-digest` is not in the index the base tag names now. To run it by hand: `gh workflow run live-overlay.yml -f only_stale=true`. A cell that stays stale has a failing overlay build; read that run's job for the cell.

A green drift check does not close the `Live Overlay Artifacts scheduled run failed` issue: it can build nothing. The next green weekly run closes it.
