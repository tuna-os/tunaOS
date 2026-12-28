---
symptom: "Adoption report shows downloads while ISO use is unknown"
area: "installer"
---

# Adoption report shows downloads while ISO use is unknown
**Symptom:** People read the count of downloads from GitHub as the adoption of ISOs.
**Cause:** The 2026-10-22 API baseline includes release cards, SBOMs and other
non-ISO assets; R2 downloads are outside the Releases API.
**Fix:** Run `scripts/adoption-snapshot.py` and keep the ISO and non-ISO
counters separate. Use the dated JSON receipt to check asset IDs and source
URLs. Request an export from R2 before you rank variants or claim usage.
