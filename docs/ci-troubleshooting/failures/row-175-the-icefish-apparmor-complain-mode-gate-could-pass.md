---
symptom: "The Icefish AppArmor complain-mode gate could pass while recording `apparmor=\"ALLOWED\"` events, which would become denials under enforcement ([#5487](https://github.com/tuna-os/tunaOS/issues/5487))"
area: "general"
legacy_row: 175
---

# The Icefish AppArmor complain-mode gate could pass while recording `apparmor="ALLOWED"` …

**Symptom:** The Icefish AppArmor complain-mode gate could pass while recording `apparmor="ALLOWED"` events, which would become denials under enforcement ([#5487](https://github.com/tuna-os/tunaOS/issues/5487))

**Measured cause:** In complain mode the kernel logs profile-rule violations as `apparmor="ALLOWED"` rather than DENIED, so zero DENIED events alone do not prove the policy is enforce-ready.

**Fix:** Both profiles now run in enforce mode. The gnome-only gate asserts AppArmor is enabled with profiles loaded, verifies `fishermand (enforce)` and `.gnome-setup-wrapped (enforce)` in process attributes, requires `tunaos.live`, and rejects per-profile `apparmor="DENIED"` events with up to 40 raw lines in the failure. It also runs partition, format, mount and copy/readback operations on a disposable loop disk under the fishermand profile and fails if they do not complete. This is representative disk coverage, not a full frontend-driven install. The `gnome` job of Build Icefish run 51032076295 (`main`, 2026-12-22) passed the AppArmor enforce-mode gate. A full install is not run, so any unexercised install path can still surface as a `DENIED` line.
