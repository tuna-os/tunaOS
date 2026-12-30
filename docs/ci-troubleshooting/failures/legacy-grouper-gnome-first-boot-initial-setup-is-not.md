---
symptom: "grouper:gnome first boot: \"Initial Setup Is Not Responding\" after Next on the Time Zone page; journal shows `accounts-daemon: Couldn't get validated language: Child process exited with code 1` right after `create user`, then nothing (#4448, iso-builder run 42912845462)"
area: "installer"
---

# grouper:gnome first boot: "Initial Setup Is Not Responding" after Next on the Time Zone …

**Symptom:** grouper:gnome first boot: "Initial Setup Is Not Responding" after Next on the Time Zone page; journal shows `accounts-daemon: Couldn't get validated language: Child process exited with code 1` right after `create user`, then nothing (#4448, iso-builder run 42912845462)

**Measured cause:** `/etc/default/locale` is a symlink to `../locale.conf` and nothing writes `/etc/locale.conf` (`locales-all` ships no default). Ubuntu's accountsservice then never answers `User.SetLanguage` (20 s gdbus timeout in a podman repro, 0 s with `LANG=C.UTF-8`). GIS calls it when it saves the account. The same journal shows pwquality's `/var/cache/cracklib/cracklib_dict.pwd: No such file or directory`: `cracklib-runtime` was not installed and bootc does not seed `/var`.

**Fix:** `build_scripts/apt-runtime-defaults.sh` (run by `99-cleanup.sh` before the `/var` wipe) writes `LANG=C.UTF-8` when the default locale dangles, and moves the cracklib dictionary to `/usr/share/cracklib` with a tmpfiles `L+` link; `10-base-packages.sh` installs `cracklib-runtime`. Test `tests/regressions/test_issue_4448_grouper_gis_language_and_cracklib.py`.
