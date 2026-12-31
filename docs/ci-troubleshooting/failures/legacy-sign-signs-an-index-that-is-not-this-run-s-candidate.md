---
symptom: "Sign signs an index that is not this run's candidate; `cosign tree <image>:<flavor>-candidate` finds nothing (Build Marlin run 44720498099: Manifest warned `served tuna-testing digest sha256:f99f966b… differs from local digestfile digest sha256:cc3ed762…`)"
area: "signing"
---

# Sign signs an index that is not this run's candidate …

**Symptom:** Sign signs an index that is not this run's candidate; `cosign tree <image>:<flavor>-candidate` finds nothing (Build Marlin run 44720498099: Manifest warned `served tuna-testing digest sha256:f99f966b… differs from local digestfile digest sha256:cc3ed762…`)

**Measured cause:** Manifest read `:<flavor>-testing` back after it pushed `:<flavor>-candidate`. Only Promote writes `-testing`, so the read-back returned the previous promotion. The Gate's `tested-digest` record compared the same stale tag.

**Fix:** Manifest reads back the `-candidate` tag it pushed. The Gate's `tested-digest` step resolves `-candidate`. Promote's `promoted-digest` step compares against the index Promote wrote.
