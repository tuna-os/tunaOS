---
symptom: "`wahoo:tuna` Build Image: `No match for argument: gnome-keyring` (#3810, run 39989009540)"
area: "desktop"
---

# `wahoo:tuna` Build Image: `No match for argument: gnome-keyring` (#3810, run 39989009540)

**Symptom:** `wahoo:tuna` Build Image: `No match for argument: gnome-keyring` (#3810, run 39989009540)

**Measured cause:** Fedora ELN dropped `gnome-keyring` for oo7. On 2026-10-24 no `dl.fedoraproject.org/pub/eln/1` repo published `gnome-keyring` or `gnome-keyring-pam`. `oo7-daemon` obsoletes `gnome-keyring < 51`, `pam_oo7` obsoletes `gnome-keyring-pam < 51`, and ELN's gdm requires `pam_oo7`. Rawhide still ships `gnome-keyring` 51.1.

**Fix:** The ELN sections in `tunaos.toml` name `oo7-daemon` and `pam_oo7`. `require_secret_service` in the desktop contract treats either `ID=eln` or `VARIANT_ID=eln` in os-release as ELN and requires oo7 there, and `gnome-keyring-daemon` everywhere else.
