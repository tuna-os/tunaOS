---
symptom: "sailfin-cosmic strict run: live session black for 40 frames, installer never appears, greetd gone from the task list ([#4538](https://github.com/tuna-os/tunaOS/issues/4538), run 43356224963)"
area: "installer"
---

# sailfin-cosmic strict run: live session black for 40 frames, installer never appears …

**Symptom:** sailfin-cosmic strict run: live session black for 40 frames, installer never appears, greetd gone from the task list ([#4538](https://github.com/tuna-os/tunaOS/issues/4538), run 43356224963)

**Measured cause:** The serial dump from a diagnostic overlay (iso-builder run 43541246573) shows `greetd.service` failed with `start-limit-hit` after five `greeter exited without creating a session`. `ls /etc/pam.d/greetd*` finds nothing. openSUSE Tumbleweed's greetd ships `/usr/lib/pam.d/greetd` but no `greetd-greeter` (greetd-0.10.3-2.6 file list), so the greeter session falls back to PAM `other` (deny). The installed image has the same gap, and the EL10 branch of `greetd-system-integration.sh` keys on `greetd` alone and would `substack` `system-auth`, which SUSE lacks. After the live PAM fix, run 43576854092 still showed `greeter exited without creating a session` with no compositor output; see #4538 for the next measurement.

**Fix:** `desktop-cosmic.sh` writes `greetd` and `greetd-greeter` PAM services in the live session when the distro provides neither. `greetd-system-integration.sh` writes whichever of the two is missing over SUSE's `common-*` stacks on openSUSE. Guarded by `tests/test_live_cosmic_greetd_pam.py` and `tests/test_greetd_integration_opensuse_pam.py`. The sailfin image and its cosmic overlay need a rebuild.
