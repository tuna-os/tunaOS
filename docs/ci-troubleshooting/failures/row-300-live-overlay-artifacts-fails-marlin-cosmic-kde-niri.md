---
symptom: "`Live Overlay Artifacts` fails `marlin:cosmic`/`kde`/`niri`/`xfce` [linux/arm64] at `podman pull`, and `hummingbird:gnome` [linux/amd64] with dnf unable to reach `repo.tunaos.org/hummingbird/20251124-x86_64/` ([#4506](https://github.com/tuna-os/tunaOS/issues/4506), run 51807682477)"
area: "desktop"
legacy_row: 300
---

# `Live Overlay Artifacts` fails `marlin:cosmic`/`kde`/`niri`/`xfce` [linux/arm64] at …

**Symptom:** `Live Overlay Artifacts` fails `marlin:cosmic`/`kde`/`niri`/`xfce` [linux/arm64] at `podman pull`, and `hummingbird:gnome` [linux/amd64] with dnf unable to reach `repo.tunaos.org/hummingbird/20251124-x86_64/` ([#4506](https://github.com/tuna-os/tunaOS/issues/4506), run 51807682477)

**Measured cause:** Two causes. The matrix offered every declared platform, but the published indexes of those marlin images list amd64 only (`skopeo inspect --raw`). And the live customize container has no mapping for `repo.tunaos.org`, which was removed on 2026-12-19; builds reach GHCR through `scripts/ghcr-repo-shim.py`.

**Fix:** `scripts/live_overlay_platform_filter.py` drops a row whose base index lacks its platform and reports it as skipped. `live-overlay.yml` runs the shim on the runner and passes `TUNA_REPO_SHIM_ADDR`; `customize-live.sh` resolves `tunaos-repo.internal` to it, points the repo files there for the dnf steps, and writes the canonical URLs back before it ends. Signature checks are unchanged.
