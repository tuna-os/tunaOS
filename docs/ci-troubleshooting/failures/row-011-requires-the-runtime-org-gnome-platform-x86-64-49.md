---
symptom: "`requires the runtime org.gnome.Platform/x86_64/49 which was not found`"
area: "desktop"
legacy_row: 11
---

# `requires the runtime org.gnome.Platform/x86_64/49 which was not found`

**Symptom:** `requires the runtime org.gnome.Platform/x86_64/49 which was not found`

**Root cause:** `customize-live.sh` only added the `tuna-os` Flatpak remote (hosts our apps), never `flathub` (hosts the runtimes those apps depend on)

**Fix:** Added `flatpak remote-add ... flathub` — flatpak resolves missing runtime refs from any configured remote
