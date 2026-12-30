---
symptom: "COSMIC (or GNOME) initial-setup \"Select a language\" list is empty and Next is disabled ([#4517](https://github.com/tuna-os/tunaOS/issues/4517), skipjack:cosmic, iso-builder run 43167831576)"
area: "installer"
legacy_row: 242
---

# COSMIC (or GNOME) initial-setup "Select a language" list is empty and Next is disabled …

**Symptom:** COSMIC (or GNOME) initial-setup "Select a language" list is empty and Next is disabled ([#4517](https://github.com/tuna-os/tunaOS/issues/4517), skipjack:cosmic, iso-builder run 43167831576)

**Measured cause:** libc has no compiled locales, so `locale -a` lists only `C`, `C.utf8` and `POSIX`. cosmic-initial-setup builds its list from `locale -a` and drops C/POSIX, so nothing is left.

**Fix:** `install-desktop.sh` installs the langpack set per OS (#5044), then `build_scripts/checks/verify-locales.sh`, called by `verify-desktop-experience.sh` at build time, checks `locale -a` (names normalised, so `xx_YY.UTF-8` counts): fewer than 200 UTF-8 locales or a lack of en_US, de_DE, fr_FR, es_ES, ja_JP, zh_CN, ar_EG or hi_IN fails the build on apk (Wolfi) and the glibc-all-langpacks OSes (el10, fedora, rawhide, eln) only. apt, zypper and pacman print a `WARNING` and continue until a build log measures their count. Regression test: `tests/regressions/test_issue_4517_cosmic_language_page_has_locales.py`. The image-installer e2e records `language-page` in `desktop-status` for COSMIC cells: the rows that the booted page lists and the `locale -a` count. Proven on a booted skipjack:cosmic by image-installer run 51493714789, USB lane: `rows` is 8, `utf8-locales` is 323 and `next-enabled` is true. `rows` counts text lines that OCR read; the picture `usb-6-language-page.png` shows five full language names, English (United States of America) selected, and an enabled Next. The CD-ROM lane of that run is `unverified`: the walk found no button on the accessibility page (0 presses). Its pictures show the setup window running past the bottom edge of the screen, with no Next in view; the cause is not known. The earlier run 51401423203 measured no language page: on both lanes the walk pressed Next once and found no button on the Wi-Fi page. The suspected cause, not proven, is the pointer that still rested on Next: the hover shade is not the accent that `accent_button` accepts. The walk now moves the pointer away after each press, and presses the last known position when a readable page shows twice without a button; `remembered-presses` counts those, and stderr has a `language walk:` line for each look.
