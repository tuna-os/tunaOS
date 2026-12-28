---
symptom: "`ghcr.io/tuna-os/<variant>:<flavor> does not resolve to an image ID` (yellowfin, even with the right ref this time)"
area: "workflow"
legacy_row: 14
---

# `ghcr.io/tuna-os/<variant>:<flavor> does not resolve to an image ID` (yellowfin, even …

**Symptom:** `ghcr.io/tuna-os/<variant>:<flavor> does not resolve to an image ID` (yellowfin, even with the right ref this time)

**Root cause:** Fix #7's Justfile change makes `dev=1` always rebuild **locally**, so the embedded image is actually tagged `localhost/<variant>:<flavor>` in containers-storage — but the recipe still hardcoded the `ghcr.io/tuna-os/` prefix

**Fix:** Changed the recipe's image ref to `localhost/<variant>:<flavor>`, matching what dev/E2E builds are now actually tagged as
