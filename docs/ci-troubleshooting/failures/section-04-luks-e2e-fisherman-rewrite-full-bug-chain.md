---
symptom: "LUKS E2E fisherman rewrite — full bug chain (2026-07-16, `fix/r2-cost-reduction`)"
area: "installer"
---

# 4. LUKS E2E fisherman rewrite — full bug chain (2026-07-16, `fix/r2-cost-reduction`)
The move of `scripts/iso-e2e.sh --luks` from raw `sudo bootc install to-disk
--block-setup tpm2-luks` to `sudo fisherman recipe.json` (per the Key
Takeaway above) surfaced a chain of real, independent bugs. Each bug became
visible only after a fix for the previous one let the run go one step further.
This record exists so the next similar migration doesn't have to re-discover
each one from scratch.

Each row of this table is its own file in this directory: `row-NNN-*.md`. `scripts/failure-catalog.py row N` prints the file of row N.

**Pattern to notice (bugs #1-14):** almost every bug here was a live-squash-specific
environment gap (missing package, missing locale, missing remote, wrong
storage driver) that a *normal* container build never hits — the live ISO's
minimal customize-time container and its overlayfs-on-overlayfs runtime
environment are much less forgiving than either a regular build or an
already-installed system. When adding new live-squash logic, assume nothing
beyond what `10-base-packages.sh` explicitly installs, and test the actual
QEMU boot — a build-time success proves nothing about the live-boot
environment.
