---
symptom: "`emerge` says `'pantheon-base/applications-menu' has a category that is not listed in /etc/portage/categories`, then `there are no ebuilds to satisfy` for an ebuild that is in `gentoo-overlay/` ([#5436](https://github.com/tuna-os/tunaOS/issues/5436))"
area: "desktop"
legacy_row: 254
---

# `emerge` says …

**Symptom:** `emerge` says `'pantheon-base/applications-menu' has a category that is not listed in /etc/portage/categories`, then `there are no ebuilds to satisfy` for an ebuild that is in `gentoo-overlay/` ([#5436](https://github.com/tuna-os/tunaOS/issues/5436))

**Measured cause:** Portage ignores a category that no repository lists. `gentoo-overlay/` used `pantheon-base` and `pantheon-extra` but had no `profiles/categories`. Reproduced with `emerge --pretend` on the stage3 that `tunaos.toml` pins; checks that read the ebuilds as text cannot see it.

**Fix:** List each new category in `gentoo-overlay/profiles/categories`. Test: `tests/test_guppy_pantheon_overlay_probe_workflow.py`.
