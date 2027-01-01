---
symptom: "`Aurora trial`: the `asahi on Fedora 45 (arm64)` leg builds, then fails in `Verify the image with its profile` (run 51592163137, [#6090](https://github.com/tuna-os/tunaOS/issues/6090))"
area: "build"
legacy_row: 260
---

# `Aurora trial`: the `asahi on Fedora 45 (arm64)` leg builds, then fails in …

**Symptom:** `Aurora trial`: the `asahi on Fedora 45 (arm64)` leg builds, then fails in `Verify the image with its profile` (run 51592163137, [#6090](https://github.com/tuna-os/tunaOS/issues/6090))

**Measured cause:** From the package metadata; the log of this run was not read. `asahi-platform-metapackage` requires its audio part only `if pipewire` and its Mesa part only `if mesa-dri-drivers`. The bare `fedora-bootc:45` trial image had no `pipewire`, so dnf selected no `speakersafetyd` or `asahi-audio`, which the verifier requires. A desktop base has both packages.

**Fix:** `build_scripts/asahi/Containerfile.aurora-trial` installs `pipewire` and `mesa-dri-drivers` before the overlay, on the asahi leg only. When you build an overlay on a bare base, read the `if` dependencies of its metapackages.
