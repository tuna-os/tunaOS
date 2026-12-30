---
symptom: "`Build Image` fails for `albacore:gnome-nvidia-hwe` and the run report shows only post-build output"
area: "workflow"
---

# A failed `Build Image` step did not report why

**Symptom:** `Build Image` fails for `albacore:gnome-nvidia-hwe` and the run report shows only post-build output (run 52650175523 on `main`, [#2518](https://github.com/tuna-os/tunaOS/issues/2518)).

**Measured cause:** The build failed before any Gate boot. The cause of the build failure is **not yet known**. The Gate boot of this cell is still **not run**, so nothing shows whether it can mount `/sysroot`.

**Fix:** This does not fix the build. `reusable-build-image.yml` now keeps the `just build` output and, when the build fails, prints the error lines and the last lines at the end of the job log and in an `Image build failed` annotation. Test: `tests/test_build_failure_excerpt.py`. Read that annotation on the next `build-albacore.yml` run.
