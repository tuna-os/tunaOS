---
symptom: "`albacore:gnome` has `dnf group list --installed` empty, no `google-noto-color-emoji-fonts` (emoji render as hex boxes), no `NetworkManager-wifi`, no CUPS, and no `glib-networking` (Extension Manager: `TLS support is not available`) ([#4308](https://github.com/tuna-os/tunaOS/issues/4308), [#4309](https://github.com/tuna-os/tunaOS/issues/4309))"
area: "desktop"
---

# `albacore:gnome` has `dnf group list --installed` empty, no …

**Symptom:** `albacore:gnome` has `dnf group list --installed` empty, no `google-noto-color-emoji-fonts` (emoji render as hex boxes), no `NetworkManager-wifi`, no CUPS, and no `glib-networking` (Extension Manager: `TLS support is not available`) ([#4308](https://github.com/tuna-os/tunaOS/issues/4308), [#4309](https://github.com/tuna-os/tunaOS/issues/4309))

**Measured cause:** `install-desktop.sh` ran `dnf group install -y --skip-unavailable …` followed by `\|\| true` (added in 62543074 for Hummingbird). `--skip-unavailable` is dnf5-only; EL10 ships dnf 4.20, which exits 2 with `dnf group: error: unrecognized arguments: --skip-unavailable` and installs nothing, and the `\|\| true` hid it. Measured on `quay.io/almalinuxorg/almalinux-bootc:10`: that command fails, while `--setopt=strict=0` exits 0 and installs the groups. `libsoup3` only *Recommends* `glib-networking` and `install_weak_deps=False` is set, so nothing else pulls it in. The rebuilt `fontconfig` also lacks stock EL10's `%transfiletriggerin` on `/usr/share/fonts`, so installing a font never refreshed `/usr/lib/fontconfig/cache`.

**Fix:** The flag is chosen by dnf major (`--skip-unavailable` for dnf5, `--setopt=strict=0` for dnf4) and a failed group transaction now emits a `::warning`. `glib-networking`, `default-fonts-core-emoji` and `google-noto-color-emoji-fonts` are also listed in `desktops.gnome.packages.el10.required`, and `install-desktop.sh` ends with `fc-cache -fs`. Guarded by `tests/test_dnf_group_install_flag_matches_the_dnf_major.py`. Verified by simulating the group install in an AlmaLinux 10 container, not by building the image.
