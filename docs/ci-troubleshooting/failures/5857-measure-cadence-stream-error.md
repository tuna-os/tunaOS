---
symptom: "`Measure CI cadence` ends with `could not read tuna-os/tunaos in full; no result` and `stream error: stream ID 1; CANCEL; received from peer` (run 53295547611)"
area: "ci"
---

# An HTTP/2 stream reset stops the CI cadence measurement

**Symptom:** `Measure CI cadence` ends with `could not read tuna-os/tunaos in full; no result` and `stream error: stream ID 1; CANCEL; received from peer` (run 53295547611).
No table and no artifact are produced.

**Measured cause:** the `TRANSIENT` pattern in `scripts/measure-ci-cadence.py`
(added in #5856) matched HTTP 5xx, timeouts and connection resets, but not the
messages `gh api` writes when the API peer cancels an HTTP/2 stream. The first
such error was treated as permanent and discarded the whole read.

**Fix:** `TRANSIENT` also matches `stream error:` (CANCEL, INTERNAL_ERROR,
REFUSED_STREAM), `http2: client connection lost`, `http2: server sent GOAWAY`
and `unexpected EOF`. 401, 404 and a rate-limit 403 are still not retried.
Test: `tests/test_measure_ci_cadence.py`
(`test_a_transient_error_is_retried_into_the_same_result`), which failed on
these four messages before the change. No measurement run has confirmed the fix.
