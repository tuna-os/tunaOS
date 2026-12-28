---
symptom: "`wolffish:base` reads \"builds: untested\" in `docs/MATRIX-STATUS.md` and has empty fields in `docs/matrix-provenance.json` while every other wolffish cell is green ([#5815](https://github.com/tuna-os/tunaOS/issues/5815))"
area: "build"
legacy_row: 150
---

# `wolffish:base` reads "builds: untested" in `docs/MATRIX-STATUS.md` and has empty fields …

**Symptom:** `wolffish:base` reads "builds: untested" in `docs/MATRIX-STATUS.md` and has empty fields in `docs/matrix-provenance.json` while every other wolffish cell is green ([#5815](https://github.com/tuna-os/tunaOS/issues/5815))

**Measured cause:** Nothing is missing from the config. `tunaos.toml` declares `wolffish:base` (stage 1, `build_image = true`); `scripts/resolve-flavor.sh wolffish base` resolves to `Containerfile.wolfi` target `base-no-de`; the `build-variant.yml` matrix selects every `build_image` flavor when `flavor` is `all`. The last run that built base was 47457578021 (2026-12-05). `build_stage_results()` in `scripts/gen-matrix-status.py` reads only runs within `BUILD_WINDOW_DAYS` (`WEEKLY_SLA_DAYS` + 1) of the newest run. Later wolffish dispatches were single-flavor (gnome, kde, cosmic, niri, tuna, xfce), so the base run fell out of the window and the cell scored untested.

**Fix:** Dispatch `build-wolffish.yml` with `flavor=base` and `publish` at its default. The maintainer approved this dispatch when ruling on #5815. No script change fixes it: the cell is scored from the newest run that asserted it. After that run, the next `Update README build status` refresh records the cell. Plain `base` has no boot gate by design. `.github/green-criteria.yml` lists `base` in `excludes_flavors` (maintainer decision of 2026-08-18). The base boot gate was taken out of `reusable-build-image.yml`. The wolffish desktop Gates prove that base boots, because they build on it. A skipped Gate job on base is expected, not a gap. So the cell needs only build evidence: one Build Wolffish run with `flavor=base` (or `all`) inside the `gen-matrix-status.py` build window. Every dispatch-only variant has the same exposure: its base cell goes stale when later dispatches are single-flavor.
