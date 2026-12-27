---
symptom: "`Either --source-imgref must be defined or this command must be executed inside a podman container`"
area: "general"
legacy_row: 18
---

#  …

**Symptom:** `Either --source-imgref must be defined or this command must be executed inside a podman container`

**Root cause:** Bug #16's fix (leave image/targetImgref empty for auto-detect) was based on a wrong reading of fisherman's docs — that auto-detect only works when bootc itself runs **inside a `podman run` container** (fisherman's `bootcViaContainer` path). Our live squash isn't a podman container at runtime, and fisherman's `bootcDirect` mode (what always runs here) calls `bootc install to-filesystem` completely natively — no container context exists to introspect at all

**Fix:** Stopped guessing/theorizing about the ref entirely: SSH into the live VM and ask it directly — `sudo podman images --format '{{.Repository}}:{{.Tag}}'`, filtered to skip untagged entries — then use whatever it actually reports as both `image`/`targetImgref`
