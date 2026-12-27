---
symptom: "Network pull stalls indefinitely mid-blob — zero output for 2+ hours before a hard `timeout 1800` (added defensively once #19 made the pull real) started firing instead"
area: "general"
legacy_row: 20
---

# Network pull stalls indefinitely mid-blob — zero output for 2+ hours before a hard …

**Symptom:** Network pull stalls indefinitely mid-blob — zero output for 2+ hours before a hard `timeout 1800` (added defensively once #19 made the pull real) started firing instead

**Root cause:** Serial log showed 41 layers pulling cleanly in under a minute (~1/sec), then complete silence starting the blob copy for layer 42/65 — no error, no further progress, ever. First theory: QEMU SLIRP Path-MTU-Discovery blackhole, fixed by clamping the guest's own interface MTU to 1400. **Disproven by a second run**: with the MTU clamp applied, the pull stalled on the exact same blob (`sha256:a525a8e1...`) for the same ~29 minutes. Checked whether that blob was anomalously large via GHCR's manifest API directly (`skopeo` isn't installed on this box; used `curl`+the registry's token endpoint instead) — it's 77MB, unremarkable next to several 200-400MB layers earlier in the same manifest that pulled fine. So this isn't a size- or MTU-triggered fragmentation issue; root cause is unresolved (plausibly SLIRP NAT connection-tracking flakiness under the GitHub Actions runner's own nested virtualization)

**Fix:** Stopped trying to prevent the stall and instead made it recoverable: pre-pull the image with `podman pull` in a retry loop (4 attempts, 600s each) before invoking fisherman. `podman pull` skips layers already present in local storage, so a retry after a stall only has to re-fetch the blob that didn't finish, not the whole image; once the image is local, fisherman's `bootcViaContainer` `CheckImage()` finds it and skips its own pull entirely. The guest-side MTU clamp (bug #20 v1) is left in place since it's harmless, but is not the operative fix. **Superseded by bug #21** — the real fix eliminates the network pull entirely.
