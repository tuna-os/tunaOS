---
symptom: "Base images older than 14 days, although the tag has a newer image"
area: "dependencies"
---

# Base image pins stay old while their tag moves (tunaOS#6085)

**Symptom.** Base images older than 14 days, although the tag has a newer image:
the `[deps] Base images older than 14 days` issue lists a variant
with `the tag has an image of <date>`, and Renovate has no PR for it.

**Cause.** `renovate.json` gives base image updates `prPriority: -1`, and the
organisation limits Renovate to three open PRs. PRs that wait for a person fill
the limit, so the base image PRs are not opened. On 2026-12-29 wolffish and
marlin still pinned images of 2026-12-10.

**Fix.** `.github/workflows/bump-base-images.yml` opens these PRs itself, for the
variants that Tuna PR images can prove. See
[DEPENDENCY-FRESHNESS.md](../../DEPENDENCY-FRESHNESS.md#the-daily-bump-workflow).
For another variant, update the pin by hand and verify it:

```bash
./scripts/check-base-image-pins.sh
python3 scripts/check-base-image-age.py --max-days 14
```
