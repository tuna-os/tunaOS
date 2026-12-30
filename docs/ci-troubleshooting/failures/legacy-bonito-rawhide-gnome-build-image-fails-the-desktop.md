---
symptom: "`bonito-rawhide:gnome` Build Image fails the desktop contract with `missing executable: none of [/usr/bin/gnome-keyring-daemon]` (run 43281761441, daily since 2026-11-04); the cell's overlay build then fails `identity-config.env is missing; the image predates the identity adapter` (live-overlay run 43358736654)"
area: "desktop"
---

# `bonito-rawhide:gnome` Build Image fails the desktop contract with …

**Symptom:** `bonito-rawhide:gnome` Build Image fails the desktop contract with `missing executable: none of [/usr/bin/gnome-keyring-daemon]` (run 43281761441, daily since 2026-11-04); the cell's overlay build then fails `identity-config.env is missing; the image predates the identity adapter` (live-overlay run 43358736654)

**Measured cause:** Rawhide's gdm now requires `pam_oo7`, which requires `oo7-daemon` (mdapi rawhide, 2026-11-13). The manifest names neither provider, so the image gets oo7 only and no `gnome-keyring-daemon`. The contract demanded gnome-keyring on every non-ELN base. `bonito:gnome-rawhide` therefore stayed at the 2026-10-03 image, which predates the identity adapter.

**Fix:** `require_secret_service` takes oo7 as the provider whenever `pam_oo7.so` ships, not only on ELN, and then requires `oo7-daemon` with it. Rebuild `bonito-rawhide` gnome and gnome-hwe, then the live overlays.
