---
symptom: "A cell's parity says pass but `digest_status` is `digest-unknown`, so the matrix withdraws it (`wolffish:kde`, run 50086832370, [#5817](https://github.com/tuna-os/tunaOS/issues/5817))"
area: "desktop"
legacy_row: 153
---

# A cell's parity says pass but `digest_status` is `digest-unknown`, so the matrix …

**Symptom:** A cell's parity says pass but `digest_status` is `digest-unknown`, so the matrix withdraws it (`wolffish:kde`, run 50086832370, [#5817](https://github.com/tuna-os/tunaOS/issues/5817))

**Measured cause:** `package-parity.sh fetch()` took the tested digest only from the `.packages` artifact's `io.tunaos.image.digest` annotation. An artifact without it (older push, or empty `IMAGE_DIGEST`) wrote no `<list>.digest`, so `parity.json` carried `tested_digest: ""`. Not measured against the registry from this environment; CI must confirm.

**Fix:** `fetch()` now falls back to the registry digest of the `<tag>-linux-amd64` platform image the build pushes beside the artifact. Regression: `tests/regressions/test_issue_5817_parity_digest_without_annotation.py`.
