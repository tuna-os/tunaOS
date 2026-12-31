---
symptom: "A failed job is re-run although its failure is not infra"
area: "ci"
---

# A failed job is re-run although its failure is not infra

**Symptom:** `Re-run infra failures` says `no logs (runner death) -> infra` for a job that has a log.

**Cause:** the classifier read every failed `gh api .../jobs/<id>/logs` call as a dead runner, so a rate limit or API 5xx re-ran a deterministic failure (tuna-os/ci#33).

**Fix:** only `HTTP 404` counts as a dead runner. Any other error leaves the run red (#5894; `tests/test_no_deterministic_reruns.py`).
