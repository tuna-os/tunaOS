---
symptom: "`flounder-sid` gnome, kde and xfce package parity stays ⬜ (unmeasured) after the marker-only and digest fallbacks ([#5840](https://github.com/tuna-os/tunaOS/issues/5840))"
area: "desktop"
legacy_row: 294
---

# `flounder-sid` gnome, kde and xfce package parity stays ⬜ (unmeasured) after the …

**Symptom:** `flounder-sid` gnome, kde and xfce package parity stays ⬜ (unmeasured) after the marker-only and digest fallbacks ([#5840](https://github.com/tuna-os/tunaOS/issues/5840))

**Measured cause:** `package-parity.sh` read `<variant>:<flavor>`. flounder-sid publishes `flounder:<flavor>-sid` (`publish_name`, `tag_suffix` in `tunaos.toml`), so the script read `flounder-sid:*`, last pushed 2026-07-13, with no `.packages` artifact. On 2026-12-26 the `flounder:<flavor>-sid` artifacts named each cell's promoted digest

**Fix:** `fetch()` resolves the name and tag with `scripts/published-image-ref.sh`. Do the same in any script that turns a variant id into an image ref
