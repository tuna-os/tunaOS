---
symptom: "Build Guppy `flavor=kde` fails in the desktop stage: `emerge: there are no ebuilds to satisfy \"x11-misc/sddm\"` (run 43560616230); the guppy:kde live overlay cannot be built"
area: "desktop"
---

# Build Guppy `flavor=kde` fails in the desktop stage …

**Symptom:** Build Guppy `flavor=kde` fails in the desktop stage: `emerge: there are no ebuilds to satisfy "x11-misc/sddm"` (run 43560616230); the guppy:kde live overlay cannot be built

**Measured cause:** Gentoo moved the ebuild to `gui-apps/sddm` (0.21.0_p20260819-r1, stable amd64). The last published guppy:kde (2026-10-20) predates the move, so nothing failed until a rebuild.

**Fix:** `[desktops.kde.packages.emerge]` names `gui-apps/sddm`. `test_guppy_kde_installs_sddm_from_its_current_atom` pins it.
