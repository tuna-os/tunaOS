---
symptom: "`ghcr.io/tuna-os/tunaos:yellowfin does not resolve to an image ID` (yellowfin only)"
area: "workflow"
legacy_row: 13
---

# `ghcr.io/tuna-os/tunaos:yellowfin does not resolve to an image ID` (yellowfin only)

**Symptom:** `ghcr.io/tuna-os/tunaos:yellowfin does not resolve to an image ID` (yellowfin only)

**Root cause:** `sudo ./scripts/iso-e2e.sh` in the workflow resets the environment, dropping the `VARIANT`/`FLAVOR` env vars the recipe-building code needs; it fell back to parsing them from the ISO filename, which (for `build-iso-tacklebox.sh`'s raw output `tunaos-<variant>-<flavor>.iso`) has a `tunaos-` project prefix the fallback parser didn't strip, producing `VARIANT=tunaos FLAVOR=yellowfin`

**Fix:** `sudo -E` in the workflow step; also hardened the fallback parser to strip a leading `tunaos-` so a future caller that forgets `-E` degrades correctly instead of building a bogus ref
