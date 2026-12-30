---
symptom: "`flatpak: command not found` in live ISO customization"
area: "installer"
---

# 1. `flatpak: command not found` in live ISO customization
**Affected workflows:** `LUKS E2E` (yellowfin:kde), any live ISO build for EL10
non-GNOME desktops.

**Symptom:**
```
./customize-live.sh: line 116: flatpak: command not found
```

**Root cause:** `build_scripts/10-base-packages.sh` installs `flatpak` in the Fedora
and apt (Debian/Ubuntu) package blocks but **not** in the EL10 (AlmaLinux/CentOS
Stream/RHEL) common-packages block (line ~214). `customize-live.sh` calls
`flatpak remote-add` unconditionally when `INSTALLER_APP` is set (i.e. any
non-GNOME desktop).

**Fix:**
1. **Primary:** Add `flatpak` to the EL10 `dnf_retry -y install` block in
   `10-base-packages.sh` (sorted alphabetically under `fastfetch`).
2. **Belt-and-suspenders:** `customize-live.sh` now checks `command -v flatpak`
   before it runs any flatpak operation. It exits with a clear error instead of
   the unclear "command not found" at line 116.

**Files changed:**
- `build_scripts/10-base-packages.sh` — added `flatpak` to EL10 packages
- `live-iso/common/src/customize-live.sh` — added flatpak guard

**Verification:** After the fix, EL10 KDE/Niri/Cosmic/Xfce images will have
flatpak in the base layer. The guard in customize-live.sh provides defense in
depth — if flatpak is ever missing again, the error message identifies the
problem immediately.

| An image-installer `Build the medium` step for a GNOME, Tuna or Pantheon cell stops with `error[E0599]` (or another rustc error) in `Compiling gnome-setup`, `FAILED: [code=101] src/gnome-setup` (run 45745385013, `gurnard:pantheon`) | A patch in `installer-medium/frontends/gnome-setup/patches/` did not compile. `apply-and-build --check-only` proves only that the series applies. A local build had compiled the working tree, not the committed patch, and no check compiled the series, so the PR (#5027) reached auto-merge | `gnome-setup series` (`.github/workflows/gnome-setup-series.yml`) runs `frontends/gnome/build.sh` in the payload builder image whenever the series or its recipe changes. Verify a patch from the pushed commit: `git archive` the series, then `apply-and-build` over a clean clone of the pin |
