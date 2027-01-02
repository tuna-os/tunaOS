---
symptom: "hummingbird:tuna installs xdg-desktop-portal-gnome 51.0-1.hum1.bfin from utah-packages, without tuna-notification-reply-with-text.patch ([#6584](https://github.com/tuna-os/tunaOS/issues/6584))"
area: "packages"
---

# hummingbird:tuna installs the unpatched xdg-desktop-portal-gnome

**Symptom:** hummingbird:tuna installs xdg-desktop-portal-gnome 51.0-1.hum1.bfin from utah-packages, without tuna-notification-reply-with-text.patch ([#6584](https://github.com/tuna-os/tunaOS/issues/6584))

**Measured cause:** The Tuna section for Hummingbird in `tunaos.toml` gives `utah-packages` priority 4 and `tunaos-hummingbird` priority 5. dnf takes the lowest priority number, so it picks utah's 51.0-1.hum1.bfin over tunaos-hummingbird's patched 51.0-2.bfin1. The installer's repository loop had no way to keep one package out of one repository. Predicted from repository metadata, then measured in a built image (below).

**Fix:** `excludepkgs = "xdg-desktop-portal-gnome"` on the `utah-packages` repository of `desktops.tuna.packages.hummingbird` (`install-desktop.sh` writes it into the `.repo` file), and the package list requires `xdg-desktop-portal-gnome >= 51.0-2.bfin1`, so the build fails on an older portal and accepts a newer one. `tests/regressions/test_issue_6584_tuna_hummingbird_takes_the_patched_portal.py`. 

**Measured in a built image:** `qualify-hummingbird-oci.yml` run `53225509062`, `tuna (control)`, a non-publishing `linux/amd64` `hummingbird:tuna` build (artifact `hummingbird-oci-tuna-control`). `rpm-qa.tsv` lists `xdg-desktop-portal-gnome	0:51.0-2.bfin1	x86_64`. The dnf transaction in `build.log` reads `xdg-desktop-portal-gnome x86_64 0:51.0-2.bfin1 tunaos-hummingbird`, while the rest of the GNOME stack (`gdm`, `gnome-remote-desktop`, `adwaita-icon-theme`) comes from `utah-packages`. The same run's `tuna (candidate)` and `tuna (package sets)` failed only on the pre-existing `tunaos-packages:hummingbird-x86_64` gap for `tuna-desktop-1.0.0~beta.3-1.bfin1` (#5926).
