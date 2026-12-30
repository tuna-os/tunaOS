---
symptom: "After the switch to the stable ring, tacklebox refuses a cell's live overlay: it is bound to an old base ([#4154](https://github.com/tuna-os/tunaOS/issues/4154))"
area: "general"
legacy_row: 179
---

# After the switch to the stable ring, tacklebox refuses a cell's live overlay: it is bound …

**Symptom:** After the switch to the stable ring, tacklebox refuses a cell's live overlay: it is bound to an old base ([#4154](https://github.com/tuna-os/tunaOS/issues/4154))

**Measured cause:** RFC 018: Promote in `reusable-build-image.yml` no longer moves the bare `:<flavor>` tag of an existing cell (only `promote-stable.yml` does), so the `Live and hardware overlays` job, which runs only when Promote writes that tag, never rebound the overlay to the base the stable tag now names.

**Fix:** `promote-stable.yml` has a `Rebind overlays` job after apply. It runs `scripts/rebind-promoted-overlays.sh` on the apply results and dispatches `live-overlay.yml` and the hardware overlay builds for each cell apply wrote. Rebind by hand: `gh workflow run live-overlay.yml -f variant=<v> -f flavors=<f> -f base_index_digest=<sha256 of the bare tag>`.
