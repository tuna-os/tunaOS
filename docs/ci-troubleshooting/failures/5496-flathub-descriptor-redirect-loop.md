---
symptom: "too many redirects"
area: "build"
---

# A build stops on `flathub.flatpakrepo` when Flathub is unwell

**Symptom:** On 2026-12-04, `curl` on `https://dl.flathub.org/repo/flathub.flatpakrepo` exited 47, too many redirects. The marlin nightly (run 47260493206) stopped in `install-desktop.sh` → `tuna-flatpak-remote.sh`, and the Icefish niri build (run 47344200167) stopped in `fetchurl`.

**Measured cause:** The build downloaded a file that has not changed since 2018-01-12, so a server fault stopped it.

**Fix:** The file is committed at `build_scripts/lib/flathub.flatpakrepo`. `fetch-flathub-repo.sh`, `Containerfile.ubuntu` and `icefish/modules/icefish-base.nix` use that copy. `tests/bats/test_fetch_flathub_repo.bats` pins its sha256. If Flathub changes its key, replace the file and the pin together.
