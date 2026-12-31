---
symptom: "`Build Snapper` `gate (kde)` stops at `upstream snap plasma-desktop-session failed to build`; snapcraft says `Failed to refresh package list: failed to run apt update` (#5661, run 51872247692)"
area: "desktop"
legacy_row: 296
---

# `Build Snapper` `gate (kde)` stops at …

**Symptom:** `Build Snapper` `gate (kde)` stops at `upstream snap plasma-desktop-session failed to build`; snapcraft says `Failed to refresh package list: failed to run apt update` (#5661, run 51872247692)

**Measured cause:** The upstream recipe adds `http://origin.archive.neon.kde.org/release`. On 2026-12-26, 2 of 6 requests to it from a build container timed out after 30 s; that this caused the CI run is inferred, its log names no host. `build_upstream` in `snapper/ci.sh` ran the recipe once

**Fix:** `build_upstream` tries three times, 60 s apart, like the in-house snaps. That was not enough: run 51915668646 failed all three, the last on `Could not connect to origin.archive.neon.kde.org:80` for `kf6-prison`. `build_upstream` now points the recipe at the CDN, `archive.neon.kde.org` (on 2026-12-26 both hosts served an `InRelease` with the same sha256). Unproven until `gate (kde)` passes
