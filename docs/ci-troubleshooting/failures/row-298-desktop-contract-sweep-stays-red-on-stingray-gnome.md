---
symptom: "`Desktop Contract Sweep` stays red on `stingray:gnome` (`terminal font is not monospaced ... 'Adwaita Mono 11'`) after the font fix is on `main`, and on `stingray:cosmic` (`no published image`) ([#5858](https://github.com/tuna-os/tunaOS/issues/5858), run 51924836818: 59/61 pass)"
area: "desktop"
legacy_row: 298
---

# `Desktop Contract Sweep` stays red on `stingray:gnome` …

**Symptom:** `Desktop Contract Sweep` stays red on `stingray:gnome` (`terminal font is not monospaced ... 'Adwaita Mono 11'`) after the font fix is on `main`, and on `stingray:cosmic` (`no published image`) ([#5858](https://github.com/tuna-os/tunaOS/issues/5858), run 51924836818: 59/61 pass)

**Measured cause:** On 2026-12-26 both cells wait for a publish; no further fault for them was found on `main`. The tested `stingray:gnome-testing` (`sha256:7cfcfaed…`) was built 2026-12-16 from `4a73205`, before the fix `594dfc218` (2026-12-22). `grouper:gnome-testing` uses the same GNOME manifest, was built 2026-12-25 from `4aa4f2b` with the fix, and passes in the same run. `ghcr.io/tuna-os/stingray` has no `cosmic` tag: the cell was declared 2026-12-16 (`f5e3bc7d9`), and the dispatches of that day were `gnome`, `kde` and `xfce`. The registry holds no Stingray tag dated after 2026-12-17, so the weekly run of 2026-12-20 (50594638744, `c4cabc44e`) published nothing: `base` failed at `Build Image` on amd64 and arm64, and every desktop cell was skipped. That commit had a fault of `main`: `4bfd346f5` (merged in `b57edafff`) gave `--cache-from` a tagged image, which buildah refuses before the first build step. `9a76c8279` (#5904) removed it at 08:03 UTC, about an hour after the run started. The link between this run and that fault is inferred from the commit history; the job log was not read. The scheduled matrix selects `cosmic`, and every dependency name of its package list resolves against the stonking archive and the PPA (read 2026-12-26, version constraints not checked, not a build)

**Fix:** Publish Stingray: the weekly Build Stingray run (cron `50 1 * * 0`, flavor `all`), or a dispatch of `build-stingray.yml`. Then read the next sweep. Unproven until a sweep passes both cells: `stingray:cosmic` has never been built, and no Stingray image with `594dfc218` exists yet. Before you fix a sweep failure, compare the creation date and revision label of the tested image with the date of the fix
