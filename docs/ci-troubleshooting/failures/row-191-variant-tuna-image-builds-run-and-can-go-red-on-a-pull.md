---
symptom: "`<variant>:tuna` image builds run, and can go red, on a pull request that changes no image. Example: PR #5960 for [#5533](https://github.com/tuna-os/tunaOS/issues/5533) changed one smoke workflow and added its verdict script. `marlin:tuna` failed with `target not found: tuna-desktop=1.0.0beta.3-1`, and `bonito-rawhide:tuna` failed with `missing required command: ffmpeg`"
area: "desktop"
legacy_row: 191
---

# `<variant>:tuna` image builds run, and can go red, on a pull request that changes no …

**Symptom:** `<variant>:tuna` image builds run, and can go red, on a pull request that changes no image. Example: PR #5960 for [#5533](https://github.com/tuna-os/tunaOS/issues/5533) changed one smoke workflow and added its verdict script. `marlin:tuna` failed with `target not found: tuna-desktop=1.0.0beta.3-1`, and `bonito-rawhide:tuna` failed with `missing required command: ffmpeg`

**Measured cause:** `.github/scripts/tuna-pr-build-inputs.sh` counts each new file in `scripts/` as an image input, unless the file is in its inert list. The new script, then directly in `scripts/`, selected all 15 variants. The two errors come from the package repositories, not from the pull request.

**Fix:** Put a script that only reads installer test results in `scripts/installer-e2e/`, which is inert. For other scripts, add the path to the detector and to the `paths` filter of `tuna-pr-images.yml`. To check first: `git diff --name-only main... \| bash .github/scripts/tuna-pr-build-inputs.sh`. The two package errors stay open. Test: `tests/test_check_proposed_hostname.py`.
