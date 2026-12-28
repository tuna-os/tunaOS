---
symptom: "`luks-e2e.yml` run 52018171740 fails in `Build dev ISO` for `hummingbird:gnome`: `customize-live.sh` runs `dnf5 install flatpak` and cannot resolve `repo.tunaos.org`"
area: "workflow"
legacy_row: 308
---

# `luks-e2e.yml` run 52018171740 fails in `Build dev ISO` for …

**Symptom:** `luks-e2e.yml` run 52018171740 fails in `Build dev ISO` for `hummingbird:gnome`: `customize-live.sh` runs `dnf5 install flatpak` and cannot resolve `repo.tunaos.org`

**Measured cause:** `scripts/build-iso-tacklebox.sh` and `scripts/build-iso-group.sh` neither started `scripts/ghcr-repo-shim.py`, copied `tunaos-repo.sh` nor exported `TUNA_REPO_SHIM_ADDR`; commit `4dbeba8e7` wired the shim only into `live-overlay.yml`, and the image's repo files still name the retired host

**Fix:** Both ISO builders call `tunaos_start_repo_shim` (`scripts/lib/repo-shim.sh`), copy `tunaos-repo.sh` into the customize dir and export `TUNA_REPO_SHIM_ADDR` in the wrapper when it is set. The shim's users dir is `/tmp/ghcr-repo-shim.users` (override `TUNAOS_REPO_SHIM_USERS`) for the ISO builders and `build-image-inner.sh` alike, because a shim already on port 8735 polls only the dir it started with. Root and unprivileged builds share it, so `tunaos_register_repo_shim_user` creates it mode 1777, repairs a 0755 dir of its own, refuses a symlink or a third user's dir, and writes the PID file with noclobber; a root-only 0755 dir made `just build` fail with `Permission denied` on `: >"$users/$$"`. `ghcr-repo-shim.py` ignores a PID file it may not unlink. `tests/test_iso_builders_wire_repo_shim.py` runs both generated wrappers with the address stripped from the child environment
