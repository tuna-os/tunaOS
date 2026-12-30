---
symptom: "The 2026-09-01 monthly sweep failed at **Build dev ISO in every cell of all 15 variants** (run 33506738063) — no cell ever reached QEMU, so no LUKS behaviour was tested at all"
area: "installer"
legacy_row: 22
---

# The 2026-09-01 monthly sweep failed at Build dev ISO in every cell of all 15 variants …

**Symptom:** The 2026-09-01 monthly sweep failed at **Build dev ISO in every cell of all 15 variants** (run 33506738063) — no cell ever reached QEMU, so no LUKS behaviour was tested at all

**Root cause:** `luks-e2e.yml` hardcoded `TACKLEBOX_SHA: fd95174` (2026-07-31). `image-versions.yaml` records that commit as a **floor, not a ceiling** — it is the one that replaced tacklebox's baked-in `--omit "tpm2-tss pcsc"` with a per-image probe — and the tracked pin moved to `f3dd168` on 2026-08-20 for tacklebox#235 ("iso-smoke on RunsOn + k8s-file logging"), because the runner images have no journald for the container and every tacklebox podman run otherwise dies in conmon. Pinned at July, this workflow could not build an ISO on those runners at all. Cross-check: `installer-smoke.yml` takes the tracked pin and built the same `marlin:kde` dev ISO successfully on 2026-09-02 (run 33634610625) — same runners, same ISO, newer tacklebox

**Fix:** Deleted the hardcoded `TACKLEBOX_SHA` from `luks-e2e.yml` so `scripts/lib/common.sh` falls back to the reviewed, Renovate-watched pin in `image-versions.yaml`. `publish-iso-groups.yml` had the same defect one month deeper (`a105d6d`, 2026-07-18, five red runs) and was unpinned with it. **Rule:** a workflow that pins tacklebox by SHA silently stops tracking the floor the moment it is written — pin in `image-versions.yaml` or not at all
