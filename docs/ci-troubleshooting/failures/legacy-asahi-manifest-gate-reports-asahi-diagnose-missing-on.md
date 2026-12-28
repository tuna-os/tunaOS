---
symptom: "Asahi manifest gate reports `asahi-diagnose missing` on EL10, or stays green after diagnostics disappear (#1411)"
area: "general"
---

# Asahi manifest gate reports `asahi-diagnose missing` on EL10, or stays green after …

**Symptom:** Asahi manifest gate reports `asahi-diagnose missing` on EL10, or stays green after diagnostics disappear (#1411)

**Measured cause:** Hyperscale `packages-asahi` aarch64 filelists, checked 2026-11-03, place `asahi-diagnose` in `/usr/sbin` in `asahi-scripts`; the verifier checked only `/usr/bin` and softened its absence.

**Fix:** Require `asahi-scripts` in the RPM overlay and accept both diagnostic paths as a hard check. Only unavailable EL10 `tiny-dfr`/unit, kernel hook and `apple-isp.ko` remain warnings, linked to [#4259](https://github.com/tuna-os/tunaos/issues/4259). Both build promotion and the daily sweep call the same verifier; fixture regression tests exercise its exit status.
