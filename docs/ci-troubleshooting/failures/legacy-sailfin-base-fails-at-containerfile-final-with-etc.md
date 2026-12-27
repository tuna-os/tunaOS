---
symptom: "Sailfin base fails at `Containerfile.final` with `/etc/sudoers: bad permissions, should be mode 0440` (Build Sailfin run 42388791951)"
area: "build"
---

# Sailfin base fails at `Containerfile.final` with …

**Symptom:** Sailfin base fails at `Containerfile.final` with `/etc/sudoers: bad permissions, should be mode 0440` (Build Sailfin run 42388791951)

**Measured cause:** `Containerfile.opensuse` moves `/usr/etc` into `/etc`, so Tumbleweed's 0444 vendor sudoers lands at `/etc/sudoers`; the tightening only looked at `/usr/etc/sudoers` when `/etc/sudoers` was absent.

**Fix:** Tighten both `/etc/sudoers` and `/usr/etc/sudoers` to 0440 when present before `visudo -c`.
