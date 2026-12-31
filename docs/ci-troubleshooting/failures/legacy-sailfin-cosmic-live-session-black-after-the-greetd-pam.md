---
symptom: "sailfin-cosmic live session black after the greetd PAM fix; greetd start-limit-hit, loginctl shows greeter sessions that last 0.4 s ([#4538](https://github.com/tuna-os/tunaOS/issues/4538), run 43590535657)"
area: "installer"
---

# sailfin-cosmic live session black after the greetd PAM fix; greetd start-limit-hit …

**Symptom:** sailfin-cosmic live session black after the greetd PAM fix; greetd start-limit-hit, loginctl shows greeter sessions that last 0.4 s ([#4538](https://github.com/tuna-os/tunaOS/issues/4538), run 43590535657)

**Measured cause:** The serial report's journal window shows `cosmic-session: thread 'main' panicked at 'failed to start settings daemon: NotFound'` right after `cosmic-comp` starts. The openSUSE zypper list omitted `cosmic-settings-daemon`, which Tumbleweed packages.

**Fix:** `tunaos.toml` and `manifests/desktops/cosmic.yaml` add `cosmic-settings-daemon` and `cosmic-settings` to the zypper list. Guarded by `tests/test_opensuse_cosmic_installs_the_settings_daemon.py`. The sailfin cosmic image and overlay need a rebuild.
