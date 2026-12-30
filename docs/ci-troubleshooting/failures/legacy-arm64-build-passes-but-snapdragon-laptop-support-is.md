---
symptom: "ARM64 build passes but Snapdragon laptop support is unclear (#3116)"
area: "build"
---

# ARM64 build passes but Snapdragon laptop support is unclear (#3116)

**Symptom:** ARM64 build passes but Snapdragon laptop support is unclear (#3116)

**Measured cause:** #3368 records postmarketOS observations and open TunaOS boot/install/update/rollback gates; an architecture manifest does not test board firmware or DTB selection.

**Fix:** Use [SNAPDRAGON.md](../../SNAPDRAGON.md) and report the exact device, image digest and hardware results.
