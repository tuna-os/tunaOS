---
symptom: "The arm64 medium build (`image-installer.yml`, `arm64` dispatch, `marlin:gnome`) stops in the Flatpak bake with `error: Nothing matches org.tunaos.letters in remote flatpark` ([#6221](https://github.com/tuna-os/tunaOS/issues/6221), [run 51992376727](https://github.com/tuna-os/tunaOS/actions/runs/51992376727))"
area: "installer"
legacy_row: 306
---

# The arm64 medium build (`image-installer.yml`, `arm64` dispatch, `marlin:gnome`) stops in …

**Symptom:** The arm64 medium build (`image-installer.yml`, `arm64` dispatch, `marlin:gnome`) stops in the Flatpak bake with `error: Nothing matches org.tunaos.letters in remote flatpark` ([#6221](https://github.com/tuna-os/tunaOS/issues/6221), [run 51992376727](https://github.com/tuna-os/tunaOS/actions/runs/51992376727))

**Measured cause:** FlatPark publishes no aarch64 ref of `org.tunaos.letters`, and `tunaos.toml` declares it for every desktop. `bake-flatpaks.sh` installed each declared ref and aborted on the first failure, while the image's `flatpak preinstall` skips a ref that no remote carries.

**Fix:** When `flatpak --default-arch` is not x86_64, `bake-flatpaks.sh` runs `flatpak remote-info --system <remote> <id>//<branch>` before each install. It leaves out a ref that the remote does not publish, prints `::warning::flatpak: <id>//<branch> is not published on <remote> for <arch>; left out of this medium` and passes the ID to `scripts/check-flatpak-medium.py --absent`. On x86_64 every ref stays mandatory. Tests: `tests/test_check_flatpak_medium.py` (`--absent`). The arm64 medium build stays unproven until a run passes.
