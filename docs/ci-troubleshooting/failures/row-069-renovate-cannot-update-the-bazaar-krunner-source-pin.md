---
symptom: "Renovate cannot update the Bazaar KRunner source pin (PR #3397)"
area: "workflow"
legacy_row: 69
---

# Renovate cannot update the Bazaar KRunner source pin (PR #3397)

**Symptom:** Renovate cannot update the Bazaar KRunner source pin (PR #3397)

**Root cause:** The git-refs manager treated the commit SHA as a named ref and supplied no full repository URL

**Fix:** Capture the named ref as `currentValue` and the SHA as `currentDigest`; supply a full `packageNameTemplate` URL. `git ls-remote` resolves `v1.3.0` to the existing `dbed96fa…` pin. The build still downloads by commit
