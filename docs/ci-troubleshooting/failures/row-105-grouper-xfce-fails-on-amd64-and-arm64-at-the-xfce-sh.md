---
symptom: "`grouper:xfce` fails on amd64 and arm64 at the `xfce.sh base && configure-desktop-runtime.sh xfce` step (Build Grouper run 46536863733, jobs 142312410122 and 142312407678). The log also shows `Could not create NMClient object`"
area: "desktop"
legacy_row: 105
---

# `grouper:xfce` fails on amd64 and arm64 at the …

**Symptom:** `grouper:xfce` fails on amd64 and arm64 at the `xfce.sh base && configure-desktop-runtime.sh xfce` step (Build Grouper run 46536863733, jobs 142312410122 and 142312407678). The log also shows `Could not create NMClient object`

**Measured cause:** The NMClient line is noise: it comes from the `network-manager` postinst in an earlier step, and the base image builds. The error is the last line before the step fails: `missing required command: orca (the screen reader)`. The xfce stage of `Containerfile.ubuntu` runs `desktop/xfce.sh base`, and its apt list does not come from `tunaos.toml`, so it has no orca. `require_screen_reader` (tunaOS#5015) stops the build. `flounder:xfce` passes because `Containerfile.debian` installs XFCE through `install-desktop.sh`, which reads `tunaos.toml`

**Fix:** `xfce.sh` and `niri.sh` install `orca` in their apt branch. `tests/regressions/test_issue_4928_apt_desktop_scripts_install_a_screen_reader.py` runs the apt branch of `xfce.sh` and the real contract check, and checks each `desktop/<name>.sh base` script that a Containerfile runs. **Find the error on the last line before `Error: building at STEP`, not the first `Error:` in the log**
