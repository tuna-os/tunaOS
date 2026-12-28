---
symptom: "Grouped ISO recipe build failure (schedule-only)"
area: "installer"
---

# 3. Grouped ISO recipe build failure (schedule-only)
**Affected workflow:** `Publish Grouped Dedup ISOs to R2` (schedule trigger only)

**Symptom:**
```
Error: read recipe .build/iso-group/yellowfin/recipe.json:
  open .build/iso-group/yellowfin/recipe.json: no such file or directory
error: Recipe 'iso-group' failed on line 182 with exit code 1
```

**Observed:** All schedule runs (`0 23 * * 0`) from 2026-06-15 through
2026-07-13 failed this way. Manual `workflow_dispatch` runs (July 15) succeeded
at the build step (they fell through to the boot gate).

**Suspected cause:** Either:
- A now-removed `iso_groups` entry (e.g. an "nvidia" suffix group) existed
  during the schedule window. Its intersection with variant flavors was empty,
  so `build-iso-group.sh` failed before it created the recipe.
- Or the schedule trigger's environment/defaults differ from workflow_dispatch
  in a way that breaks the matrix generation (`generate-matrix` step).

**Status:** Not yet root-caused. The schedule failures have stopped since we
simplified the config to two groups (flagship + community). Monitor the next
Sunday run (2026-07-20).
