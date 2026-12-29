---
symptom: "Build Icefish builds every flavor on a pull request that changes no Icefish input"
area: "ci"
---

# Build Icefish builds every flavor on a pull request that changes no Icefish input

**Cause.** `scripts/icefish-changed-flavors.py` loads two checkouts as `path:`
flakes. Such a flake has no commit, so its `lastModifiedDate` comes from the
file times, and `flake.nix` stamps it into the images (`build.created`). Two
checkouts made at different seconds gave different derivation paths.

Measured 2026-12-29 with `nixos/nix:2.36.1`: two identical trees with file times
7 seconds apart gave different `base-image` derivations. With real worktrees and
a docs-only commit, the script printed all 8 flavors.

**Fix.** The script gives both trees one file time before it evaluates them. The
same docs-only commit then printed `[]`, and a change to the KDE module printed
`["kde"]`.
