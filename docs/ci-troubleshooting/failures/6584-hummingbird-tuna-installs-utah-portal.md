---
symptom: "hummingbird:tuna installs xdg-desktop-portal-gnome 51.0-1.hum1.bfin from utah-packages, without tuna-notification-reply-with-text.patch ([#6584](https://github.com/tuna-os/tunaOS/issues/6584))"
area: "packages"
---

# hummingbird:tuna installs the unpatched xdg-desktop-portal-gnome

**Symptom:** hummingbird:tuna installs xdg-desktop-portal-gnome 51.0-1.hum1.bfin from utah-packages, without tuna-notification-reply-with-text.patch ([#6584](https://github.com/tuna-os/tunaOS/issues/6584))

**Measured cause:** The Tuna section for Hummingbird in `tunaos.toml` gives `utah-packages` priority 4 and `tunaos-hummingbird` priority 5. dnf takes the lowest priority number, so it picks utah's 51.0-1.hum1.bfin over tunaos-hummingbird's patched 51.0-2.bfin1. The installer's repository loop had no way to keep one package out of one repository. From published repository metadata; no image was built.

**Fix:** `excludepkgs = "xdg-desktop-portal-gnome"` on the `utah-packages` repository of `desktops.tuna.packages.hummingbird` (`install-desktop.sh` writes it into the `.repo` file), and the package list requires `xdg-desktop-portal-gnome >= 51.0-2.bfin1`, so the build fails on an older portal and accepts a newer one. `tests/regressions/test_issue_6584_tuna_hummingbird_takes_the_patched_portal.py`. Confirm in a built image: `rpm -q xdg-desktop-portal-gnome`.
