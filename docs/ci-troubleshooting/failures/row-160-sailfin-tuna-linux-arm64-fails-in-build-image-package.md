---
symptom: "`sailfin:tuna` `linux-arm64` fails in Build Image: `Package 'tuna-desktop-1.0.0~beta.3-1' not found` ([#5813](https://github.com/tuna-os/tunaOS/issues/5813), run 49887451608)"
area: "desktop"
legacy_row: 160
---

# `sailfin:tuna` `linux-arm64` fails in Build Image …

**Symptom:** `sailfin:tuna` `linux-arm64` fails in Build Image: `Package 'tuna-desktop-1.0.0~beta.3-1' not found` ([#5813](https://github.com/tuna-os/tunaOS/issues/5813), run 49887451608)

**Measured cause:** The repo definition and arch mapping are right (`repo.tunaos.org/rpm/opensuse-tumbleweed/$basearch/`). The index is incomplete: its `primary.xml.gz` lists `tuna-desktop` `1.0.0~beta.1-1` and `1.0.0~beta.2-1` under `aarch64`, but `beta.3-1` only under `x86_64`. Measured with `curl` on the two `repomd.xml`/`primary.xml.gz` files on 2026-12-17.

**Fix:** `tunaos.toml` now builds `sailfin:tuna` for `linux/amd64` only, like every other tuna cell. Restore `linux/arm64` once tunaos-packages publishes `beta.3` for aarch64. The amd64 boot test is tracked in #5675. After a platform change, regenerate the countme allowlist (`scripts/generate-countme-allowlist.py`). CI must confirm a Build Sailfin run builds `tuna` on amd64.
