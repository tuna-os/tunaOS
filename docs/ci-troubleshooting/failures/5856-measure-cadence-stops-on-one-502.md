---
symptom: "`Measure CI cadence` ends with `could not read tuna-os/tunaos in full; no result` and `HTTP 502` on a jobs listing page (run 52961921118)"
area: "ci"
---

# One HTTP 502 stops the CI cadence measurement

**Symptom:** `Measure CI cadence` ends with `could not read tuna-os/tunaos in full; no result` and `HTTP 502` on a jobs listing page (run 52961921118).
No table and no artifact are produced.

**Measured cause:** `get_page` in `scripts/measure-ci-cadence.py` called
`gh api` once. One run of the measurement can read about 400 jobs, and a single
server error discarded all of them. Run 52960866092 also failed; its log was not
checked.

**Fix:** tunaOS#5856. `get_page` makes up to 5 attempts, with waits of 2, 4, 8
and 16 seconds, for HTTP 500, 502, 503, 504, network timeouts and connection
resets. Other errors are not retried, and a partial listing is still refused.
The job timeout is 45 minutes. Test: `tests/test_measure_ci_cadence.py`. No
measurement run has confirmed the fix.
