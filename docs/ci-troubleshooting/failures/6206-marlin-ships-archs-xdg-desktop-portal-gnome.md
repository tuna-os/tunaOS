---
symptom: "pacman -Q xdg-desktop-portal-gnome"
area: "build"
---

# Marlin ships Arch's xdg-desktop-portal-gnome, not the TunaOS build (#6206)

**Symptom:** `pacman -Q xdg-desktop-portal-gnome` on a Marlin image reports Arch's version (`51.0-2`), although `[tunaos]` publishes `51.0-2.1` with the inline-reply patch.

**Cause:** pacman takes the first repository that provides a name and does not compare versions across repositories. The `gnome` stage of `Containerfile.arch` never added `[tunaos]`, and `niri` and `tuna` appended it after `[extra]`. Measured 2026-12-30: `extra.db` has `51.0-2`, `tunaos.db` has `51.0-2.1`.

**Fix:** `build_scripts/desktop/arch-tunaos-repo.sh add` lists `[tunaos]` before `[extra]`. `install-desktop.sh` reinstalls `tunaos/xdg-desktop-portal-gnome` and fails the build on a version mismatch. Test: `tests/regressions/test_issue_6206_marlin_portal_comes_from_tunaos.py`.
