---
symptom: "`stingray:tuna` reads \"builds: untested\" and \"boots: fail\" in `docs/MATRIX-STATUS.md` (boot run 49125257369, 2026-12-13, `promoted-digest-unavailable`; [#5814](https://github.com/tuna-os/tunaOS/issues/5814))"
area: "boot"
legacy_row: 152
---

# `stingray:tuna` reads "builds: untested" and "boots: fail" in `docs/MATRIX-STATUS.md` …

**Symptom:** `stingray:tuna` reads "builds: untested" and "boots: fail" in `docs/MATRIX-STATUS.md` (boot run 49125257369, 2026-12-13, `promoted-digest-unavailable`; [#5814](https://github.com/tuna-os/tunaOS/issues/5814))

**Measured cause:** The cell is declared and builds. `scripts/resolve-flavor.sh stingray tuna` resolves to `Containerfile.ubuntu` with `DESKTOP_FLAVOR=tuna`; the `tideforge/ubuntu-rolling` index serves `tuna-desktop 1.0.0~beta.3-1` for amd64 and arm64 and needs `libc6 >= 2.44`, which the pinned base (`ubuntu:rolling`, 26.10, glibc 2.44-1ubuntu2) provides. Build Stingray run 47633375908 (2026-12-06) built, gated and promoted `tuna`. Run 49125257369 (2026-12-13) built `tuna/linux-amd64` and passed Desktop contract and Sign, then its Gate step "Boot and verify" failed with exit 7 (Corral: `the post-boot hook never reported`); `xfce` failed the same run with exit 6 and passed its Gate on re-dispatch 49891933414. No later run covered `tuna`: the dispatches of 2026-12-16 were `gnome`, `kde` and `xfce`. The failed run did not promote, so there is no promoted digest to bind (`promoted-digest-unavailable`), and `build_stage_results()` in `scripts/gen-matrix-status.py` only scores runs inside `BUILD_WINDOW_DAYS`, which dropped the 2026-12-06 build.

**Fix:** No dispatch is needed: the weekly scheduled Build Stingray run (cron `50 1 * * 0`, flavor `all`) covers `tuna`, and its Gate decides whether exit 7 recurs. On exit 7 `scripts/corral-boot-gate.sh` now writes the `serial.log` lines that name the hook (`corral-postboot`, `ssh.service`, `sshd.service`, `Detected first boot`, `Removed .*multi-user.target.wants`) as `::error title=corral exit 7::` annotations, at most 20, or one annotation saying the console never mentions the hook. Look for `Removed '/etc/systemd/system/multi-user.target.wants/corral-postboot.service'` (section 10, item 10 has that cause and fix). If the cell cannot pass on 26.10, remove it from `tunaos.toml` and record the reason here.
