---
symptom: "A green Mesa source check is mistaken for a repaired desktop"
area: "mesa"
---

# A green Mesa source check is mistaken for a repaired desktop

**Symptom:** A green Mesa source check is mistaken for a repaired desktop

**Measured cause:** The source-only smoke checks refusal, synthetic archive integrity and owned cleanup; it does not build or sign Mesa, load an OCI image or run GDM.

**Fix:** Keep runtime acceptance open. Use a separately approved exact-head manual run and inspect the actual probe, installed-package, compositor-renderer and visible session evidence.
