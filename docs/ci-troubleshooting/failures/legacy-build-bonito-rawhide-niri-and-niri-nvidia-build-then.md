---
symptom: "`Build Bonito-rawhide`: `niri` and `niri-nvidia` build, then `Desktop contract` fails with `TUNAOS_WISHLIST_FAIL misses=1` (`kmscon-pango`) and `Promote` is skipped ([run 51821471137](https://github.com/tuna-os/tunaOS/actions/runs/51821471137), [#6271](https://github.com/tuna-os/tunaOS/pull/6271))"
area: "nvidia"
---

# `Build Bonito-rawhide`: `niri` and `niri-nvidia` build, then `Desktop contract` fails …

**Symptom:** `Build Bonito-rawhide`: `niri` and `niri-nvidia` build, then `Desktop contract` fails with `TUNAOS_WISHLIST_FAIL misses=1` (`kmscon-pango`) and `Promote` is skipped ([run 51821471137](https://github.com/tuna-os/tunaOS/actions/runs/51821471137), [#6271](https://github.com/tuna-os/tunaOS/pull/6271))

**Measured cause:** Rawhide had no `kmscon-pango` on 2026-12-25. `optional` in `tunaos.toml` only lets the install go on without a package. `verify-package-wishlist.sh` still counts it as a miss, and the PR image checks do not build `bonito-rawhide:niri`.

**Fix:** `kmscon-pango` is in `build_scripts/checks/package-miss-allowlist.txt`. Add an optional package that a rolling base can lose to that file in the same PR.
