---
symptom: "Fedora **43** still referenced after bonito moved to **44** — and one reference is functional, not commentary"
area: "general"
legacy_row: 38
---

# Fedora 43 still referenced after bonito moved to 44 — and one reference is functional …

**Symptom:** Fedora **43** still referenced after bonito moved to **44** — and one reference is functional, not commentary

**Root cause:** `FEDORA-BASE-POLICY.md` commits the project to one Fedora stable at a time and bonito tracks **44**; `build-config.yml` and `registry-map.yaml` both say 44, and `test_fedora_base_currency.bats` already guards that pair. What nothing guarded: `build_scripts/overlay/overrides/nvidia/20-nvidia.sh` hardcoded `NVIDIA_RELEASEVER="${FEDORA_AKMODS_VERSION:-43}"` — the fallback used when the akmods bundle carries no readable dist tag. On a Fedora 44 image that pointed negativo17's `fedora-nvidia` repo at **releasever 43**: kmod and userspace from different Fedora releases, the exact mismatch the dist-tag derivation directly above it exists to prevent. (The `:43` in `get-base-image.sh`'s header is historical commentary about a drift already fixed, not a live pin)

**Fix:** Bumped to 44, verified upstream first rather than assumed: negativo17 `fedora-43` and `fedora-44` both return HTTP 200 and `fedora-45` returns 404, so this is a currency bump, not a reachability fix, and it does not get ahead of the policy's N+1 sequencing. The new `test_fedora_base_currency.bats` case derives the expected value from **bonito's `build-config` base** instead of hardcoding 44, so the next transition fails loudly here — confirmed to fail when reverted to 43. Stale `fedora-bootc:43` fixtures in `test_lib.bats` refreshed too. **The pattern this file keeps re-learning:** a version pin living in more than one place needs something that compares the copies, or the copy nobody looks at goes stale silently
