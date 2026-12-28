---
symptom: "`localhost/<variant>:<flavor>` (or `ghcr.io/...`) — `does not resolve to an image ID`"
area: "workflow"
legacy_row: 16
---

# `localhost/<variant>:<flavor>` (or `ghcr.io/...`) — `does not resolve to an image ID`

**Symptom:** `localhost/<variant>:<flavor>` (or `ghcr.io/...`) — `does not resolve to an image ID`

**Root cause:** Neither ref is a queryable tag in the live squash's actual containers-storage, even though `localhost/<variant>:<flavor>` is literally what tacklebox's own `recipe.json` embeds — it isn't preserved as a lookup-able tag once squashed

**Fix:** For non-composefs (default): leave `image` and `targetImgref` **empty**, so fisherman adds no `--source-imgref` at all and bootc auto-detects the running container natively — the documented behavior for exactly this case (see fisherman's `recipe.Validate()` comment). Composefs (grouper) still needs a real ref (skopeo has to copy from containers-storage by name before bootc runs), so it's unresolved there — moot for now since bug #17 blocks grouper before install is ever reached
