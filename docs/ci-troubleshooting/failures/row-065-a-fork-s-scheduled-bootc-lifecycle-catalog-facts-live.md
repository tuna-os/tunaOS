---
symptom: "A fork's scheduled `bootc-lifecycle`, `catalog-facts`, `live-overlay`, `verify-asahi` or `publish-iso-groups` run reports green or skipped while checking `ghcr.io/tuna-os/...`, not the fork's images"
area: "fork"
legacy_row: 65
---

# A fork's scheduled `bootc-lifecycle`, `catalog-facts`, `live-overlay`, `verify-asahi` or …

**Symptom:** A fork's scheduled `bootc-lifecycle`, `catalog-facts`, `live-overlay`, `verify-asahi` or `publish-iso-groups` run reports green or skipped while checking `ghcr.io/tuna-os/...`, not the fork's images

**Root cause:** Each workflow wrote `ghcr.io/tuna-os/` into its ref (three ISO jobs also pinned `GITHUB_REPOSITORY_OWNER: tuna-os`), so a fork probed, pulled and pushed TunaOS's destination. `git grep 'ghcr.io/tuna-os'` over `.github`, `scripts`, `just`, `Containerfile.custom` and `custom` found 28 code lines before the change

**Fix:** Refs take `scripts/publish-destination.sh` (`[build.publish]`, else `ghcr.io` plus the repository owner); matrix workflows resolve it once in `generate-matrix` and pass `needs.generate-matrix.outputs.destination`. 6 lines remain, each a TunaOS-owned dependency or an example, listed with a reason in `tests/test_derived_publish_refs.py`, which runs each expression for the stock repository and for a fork and fails on a new literal outside that list
