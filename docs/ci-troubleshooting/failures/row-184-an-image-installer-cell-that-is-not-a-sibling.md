---
symptom: "An image-installer cell that is not a sibling (yellowfin:kde, yellowfin:niri, skipjack:niri) passes stages 1-6 on both boots and the e2e step exits 3; the stage record reads `{\"id\": \"switch-rollback\", \"status\": \"todo\", \"note\": \"no --candidate digest given\"}` and the log of \"Resolve baseline and candidate\" reads `candidate is missing or already :testing` (nightlies 48900317732 to 50063937566, [#5829](https://github.com/tuna-os/tunaOS/issues/5829))"
area: "installer"
legacy_row: 184
---

# An image-installer cell that is not a sibling (yellowfin:kde, yellowfin:niri …

**Symptom:** An image-installer cell that is not a sibling (yellowfin:kde, yellowfin:niri, skipjack:niri) passes stages 1-6 on both boots and the e2e step exits 3; the stage record reads `{"id": "switch-rollback", "status": "todo", "note": "no --candidate digest given"}` and the log of "Resolve baseline and candidate" reads `candidate is missing or already :testing` (nightlies 48900317732 to 50063937566, [#5829](https://github.com/tuna-os/tunaOS/issues/5829))

**Root cause:** `skopeo inspect --format '{{.Digest}}' <image>-candidate` failed, and the step then set the candidate to empty. `yellowfin:kde-candidate` and `:niri-candidate` are indexes with only an `amd64/v2` manifest (skopeo: `no image found in image index for architecture "amd64", variant ""`; their builds fail, row 147). `skipjack:niri-candidate` is an index with no manifest. A candidate equal to `-testing` was dropped the same way. `finish()` turns a `todo` stage into exit 3

**Fix:** The step switches to the `-testing` digest when `-candidate` is unreadable or the same build, as a sibling does (#5378). The installed system boots the medium's own build (yellowfin:kde booted `sha256:5fe8d8cb`, `-testing` is `sha256:f854678b`, run 49858859852), so the switch is real. The step writes a `::warning::` that names the unreadable tag. The partial `-candidate` index is a separate publish defect
