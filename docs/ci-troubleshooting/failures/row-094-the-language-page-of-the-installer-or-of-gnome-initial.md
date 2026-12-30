---
symptom: "The language page of the installer, or of GNOME Initial Setup, shows boxes for Chinese and Japanese names (`albacore:tuna`, run 46196582757)"
area: "installer"
legacy_row: 94
---

# The language page of the installer, or of GNOME Initial Setup, shows boxes for Chinese …

**Symptom:** The language page of the installer, or of GNOME Initial Setup, shows boxes for Chinese and Japanese names (`albacore:tuna`, run 46196582757)

**Measured cause:** The Tuna images carried no CJK font. #5123 added one to the Fedora profile only

**Fix:** tunaOS#5171 adds `default-fonts-cjk-sans`, `fonts-noto-cjk`, `noto-fonts-cjk` or `google-noto-sans-cjk-fonts` to the other bases that have one, with a comment that names the run. Each variant needs one rebuild to show it
