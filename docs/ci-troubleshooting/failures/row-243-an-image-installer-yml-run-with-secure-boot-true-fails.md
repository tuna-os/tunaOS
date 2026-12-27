---
symptom: "An `image-installer.yml` run with `secure_boot=true` fails in `Prepare host` with exit code 1. All build and e2e steps are skipped, and `gpu-preflight.txt` and `comparison.json` are absent (run 51235381040, `albacore:gnome`, [#4955](https://github.com/tuna-os/tunaOS/issues/4955))"
area: "installer"
legacy_row: 243
---

# An `image-installer.yml` run with `secure_boot=true` fails in `Prepare host` with exit …

**Symptom:** An `image-installer.yml` run with `secure_boot=true` fails in `Prepare host` with exit code 1. All build and e2e steps are skipped, and `gpu-preflight.txt` and `comparison.json` are absent (run 51235381040, `albacore:gnome`, [#4955](https://github.com/tuna-os/tunaOS/issues/4955))

**Measured cause:** Inferred from the step result and the exit code; the `visudo` message was not read. The step stopped before it created `$WORK`, and `apt-get` exits 100 on an error, not 1. That leaves `sudo visudo -c`, which only a `secure_boot` run executes. With no `-f` it also checks the owner and mode of `/etc/sudoers` and of each included file, and the runner image owns those files.

**Fix:** Check only the file that the step writes: `sudo visudo -cf /etc/sudoers.d/medium-secure-boot`, with an `::error::` line that names it. `Build the medium` still stops when sudo drops `MEDIUM_SECURE_BOOT`. Test: `test_the_install_step_keeps_the_secure_boot_mode_through_sudo_only_when_asked` in `tests/test_installer_e2e_harness.py`. Confirmed: run 51318804315 (`albacore:gnome`, 2026-12-23) had the fix and passed `Prepare host`.
