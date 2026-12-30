---
symptom: "A library source test finds `_derive_name` only without a cache (#2412)"
area: "build"
---

# A library source test finds `_derive_name` only without a cache (#2412)

**Symptom:** A library source test finds `_derive_name` only without a cache (#2412)

**Measured cause:** The five OS fixtures in `tests/test_build_library_contract.py` show that `lib.sh` defines this helper inside the cold detection branch. The cache restores flags, not functions.

**Fix:** Test cold and cached function lists separately. Copy `lib/reporting.sh` with the facade in test fixtures; reporting helpers load on both paths.
