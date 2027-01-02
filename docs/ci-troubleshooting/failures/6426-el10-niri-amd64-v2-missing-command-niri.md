---
symptom: "missing required command: niri"
area: "build"
---

# EL10 `niri` fails on `linux/amd64/v2` with `missing required command: niri`

**Symptom:** `build-yellowfin.yml` run 53216802327 failed on
`yellowfin / niri / linux-amd64-v2` with `missing required command: niri`
(`require_command` in `build_scripts/checks/verify-desktop-experience.sh`),
and skipped signing and promotion, so `yellowfin:niri` was not published.

**Cause:** Commit `0a5ca00de` moved EL10 `niri`, `dgop` and `danksearch` into
the `tunaos-niri-tools` companion repo (`[[desktops.niri.packages.el10.repos]]`
in `tunaos.toml`, `arch = "x86_64"`, baseurl `repo/10/x86_64/`). That repo is
the x86-64-v3 build. `_td_companion_serves` in
`build_scripts/desktop/install-desktop.sh` skips an `arch = "x86_64"` repo when
`is_x86_64_v2` holds, so the v2 image installed no `niri`. The four EL10 niri
flavors (yellowfin and albacore, `niri` and `niri-hwe`) omitted `platforms` and
inherited `linux/amd64/v2` from their variant.

**Fix:** Set `platforms = ["linux/amd64", "linux/arm64"]` on those four
flavors, as `cosmic` does.
`tests/regressions/test_issue_6426_el10_niri_excludes_amd64_v2.py` holds it.
