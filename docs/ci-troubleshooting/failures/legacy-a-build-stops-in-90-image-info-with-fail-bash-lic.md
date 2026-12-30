---
symptom: "A build stops in `90 Image Info` with `FAIL: bash -lic: output lacks \"part of <project>\"`, `output names an upstream project`, or `a user's ~/.config/fastfetch does not win`, then `TUNAOS_FASTFETCH_FAIL`"
area: "build"
---

# A build stops in `90 Image Info` with …

**Symptom:** A build stops in `90 Image Info` with `FAIL: bash -lic: output lacks "part of <project>"`, `output names an upstream project`, or `a user's ~/.config/fastfetch does not win`, then `TUNAOS_FASTFETCH_FAIL`

**Measured cause:** projectbluefin/common's shared layer ships `/etc/profile.d/ublue-fastfetch.sh` and `ublue-fastfetch.fish`, which alias `fastfetch` to `ublue-fastfetch` (Bluefin's config, `--config`). Measured in ghcr.io/tuna-os/bonito (main 69f7e8a): with only that alias, interactive bash printed Bluefin's layout and ignored a user config. Our old `zz-` alias used `--config` too, so a user config never won. Aliases exist only in interactive shells, so `bash -lc` hides them.

**Fix:** `90-image-info.sh` deletes the two alias files and `/usr/bin/ublue-fastfetch` after every common copy. Do not alias `fastfetch`; `system_files` aliases only `neofetch`. If common renames its files, add the new paths to that `rm`. Bats: `test_fastfetch_precedence.bats`.
