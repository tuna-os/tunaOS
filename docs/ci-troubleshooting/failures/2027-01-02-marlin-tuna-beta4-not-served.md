---
symptom: "target not found: tuna-desktop=1.0.0beta.4-1"
area: "desktop"
---

# `marlin:tuna` pins a `tuna-desktop` that the Arch index no longer serves

**Symptom:** the `marlin:tuna` build stops with
`target not found: tuna-desktop=1.0.0beta.4-1`, and every pull request that
builds the Tuna cells fails `gnome-setup series builds` in the merge queue.

**Cause:** the pacman index keeps one version of a package. It moved to beta.5
(both `x86_64` and `aarch64` served `1.0.0beta.5-1` on 2027-01-02).

**Fix:** move both Arch pins to the served version. See
[row 195](row-195-marlin-tuna-stops-with-target-not-found-tuna-desktop-1.md)
for how to read it.
