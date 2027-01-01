---
symptom: "`ISO yellowfin:kde` fails on linux-arm64 about 27 s after `[offline-store] verifying layers of ghcr.io/tuna-os/yellowfin:kde-linux-arm64 in embedded store`, with `Error: verify offline payload ... in the staged store: sh -c timeout 1800 skopeo copy ...` (runs 51626466134 and 51732171348, [#6175](https://github.com/tuna-os/tunaOS/issues/6175); linux-amd64 passed in 51732171348)"
area: "installer"
legacy_row: 274
---

# `ISO yellowfin:kde` fails on linux-arm64 about 27 s after …

**Symptom:** `ISO yellowfin:kde` fails on linux-arm64 about 27 s after `[offline-store] verifying layers of ghcr.io/tuna-os/yellowfin:kde-linux-arm64 in embedded store`, with `Error: verify offline payload ... in the staged store: sh -c timeout 1800 skopeo copy ...` (runs 51626466134 and 51732171348, [#6175](https://github.com/tuna-os/tunaOS/issues/6175); linux-amd64 passed in 51732171348)

**Measured cause:** tacklebox's offline payload check copied to `docker-archive:/dev/null`. That needs a Docker manifest, which cannot describe zstd layers. Annotations of run 51783878595: `zstd compression is not supported for docker images`. The `niri` arm64 and `xfce-nvidia` amd64 failures of run 51626466134 are not diagnosed.

**Fix:** Fixed in tacklebox#625 (the check copies to `dir:`), used here from pin `2f57899`. A failed `build-iso-tacklebox.sh` build also repeats the end of the last `Error:` block as up to 8 `::error::` annotations of 300 characters and prints `df -h`. Read them in order as one text: a long line is split. Test: `tests/bats/test_tacklebox_failure_report.bats`.
