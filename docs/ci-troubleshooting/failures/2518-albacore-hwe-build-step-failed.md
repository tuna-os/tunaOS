---
symptom: "`Build Image` fails for `albacore:gnome-nvidia-hwe` and the run report shows only post-build output"
area: "workflow"
---

# A failed `Build Image` step did not report why

**Symptom:** `Build Image` fails for `albacore:gnome-nvidia-hwe` and the run report shows only post-build output (run 52650175523 on `main`, [#2518](https://github.com/tuna-os/tunaOS/issues/2518)).

**Measured cause:** The build failed before any Gate boot. The cause of that build failure was not known at the time (see the later measurement below). The Gate boot of this cell is still **not run**, so nothing shows whether it can mount `/sysroot`.

**Fix:** This does not fix the build. `reusable-build-image.yml` now keeps the `just build` output and, when the build fails, prints the error lines and the last lines at the end of the job log and in an `Image build failed` annotation. Test: `tests/test_build_failure_excerpt.py`. Read that annotation on the next `build-albacore.yml` run.

## Cause of the build failure, measured later

**Symptom:** `nothing provides xorg-x11-server-Xorg(x86-64) needed by xorg-x11-nvidia-3:620.85.02-1.fc44.x86_64` in `Build Image` (run 52755686118, `albacore:gnome-nvidia-hwe`).

**Measured cause:** `20-nvidia.sh` adds every companion RPM of the akmods bundle at the kmod's version to the kmod's transaction. The fc44 bundle holds `xorg-x11-nvidia`, which needs an Xorg server. EL10 has none. In the negativo17 fedora-44 repodata, `nvidia-xconfig` requires `xorg-x11-nvidia`, so it has the same need.

**Fix:** When a Fedora akmods bundle goes onto a non-Fedora base, `20-nvidia.sh` skips `xorg-x11-nvidia` and `nvidia-xconfig`. Bonito and the `centos-10` cells do not change. Test: `tests/bats/test_nvidia_overlay.bats`.

**Not yet run:** the rebuilt image and its Gate boot. Nothing shows yet that the image builds, or that it mounts `/sysroot`.
