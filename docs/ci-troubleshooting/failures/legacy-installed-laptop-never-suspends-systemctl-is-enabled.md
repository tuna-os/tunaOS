---
symptom: "Installed laptop never suspends: `systemctl is-enabled suspend.target` prints `masked`, `CanSuspend=no`, and with the lid closed logind logs `Unit suspend.target is masked, refusing operation.` ~100 times a second ([#4305](https://github.com/tuna-os/tunaOS/issues/4305))"
area: "build"
---

# Installed laptop never suspends: `systemctl is-enabled suspend.target` prints `masked` …

**Symptom:** Installed laptop never suspends: `systemctl is-enabled suspend.target` prints `masked`, `CanSuspend=no`, and with the lid closed logind logs `Unit suspend.target is masked, refusing operation.` ~100 times a second ([#4305](https://github.com/tuna-os/tunaOS/issues/4305))

**Measured cause:** `build_scripts/26-packages-post.sh` ran `systemctl mask suspend.target hibernate.target hybrid-sleep.target suspend-then-hibernate.target` (51a693a, "prevent VM sleep in walkthroughs"). That script builds the installed image, not only the live ISO. One two-hour lid-closed period logged about 597,000 retry lines.

**Fix:** The mask is removed from the installed-image build; the live installer session masks the targets itself in `live-iso/common/src/desktop-*.sh`. Guarded by `tests/test_an_installed_image_does_not_mask_sleep_targets.py`. Not covered: `suspend-then-hibernate` as the lid default still logs a fallback warning on Secure Boot hosts where lockdown refuses hibernation.
