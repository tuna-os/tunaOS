---
symptom: "Bonito build succeeds despite bootc lint findings (#3001)"
area: "boot"
---

# Bonito build succeeds despite bootc lint findings (#3001)

**Symptom:** Bonito build succeeds despite bootc lint findings (#3001)

**Measured cause:** `99-cleanup.sh` calls `lint_image`; `lib.sh` returns success after findings unless `BOOTC_LINT_FATAL=1`.

**Fix:** Read the grouped output and step summary. Re-run lint against the candidate digest; apply the [Fedora readiness review](../../FEDORA-OUTREACH-READINESS.md) before outreach.
