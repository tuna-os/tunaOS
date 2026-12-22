---
tags: [packages, gnome, fonts]
---

# Debian's and Ubuntu's fonts-adwaita has no Adwaita Mono

Trap: `fonts-adwaita` holds only documentation and depends on `fonts-adwaita-sans`; neither has Adwaita Mono, which common's `zz0-bluefin-modifications.gschema.override` names as the terminal font. fontconfig then answers with a proportional font and no error (tunaOS#5970).
Do instead: on apt use `Monospace 11` (`build_scripts/desktop/apt-monospace-font.sh`). RPM bases package `adwaita-mono-fonts`; Arch, openSUSE and Wolfi put both fonts in `adwaita-fonts`. Check with `fc-match -f '%{family} %{spacing}' '<family>'`: a monospaced font prints 100.
