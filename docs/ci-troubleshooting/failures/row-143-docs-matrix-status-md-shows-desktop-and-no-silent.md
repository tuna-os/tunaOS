---
symptom: "`docs/MATRIX-STATUS.md` shows `desktop` and `no_silent_omissions` as `digest-mismatch` against an older Desktop Contract Sweep, although the build that promoted the image passed its own `Desktop contract` job. In that job, `Resolve tested platform digest` shows success (it has `continue-on-error`), and the step after it, `tested-digest: `, is skipped with an empty name. The step log has `level=fatal msg=\"get credentials: reading JSON file \\\"/run/user/1001/containers/auth.json\\\": ... permission denied\"` (run 48073096053, job 147546403367, [#5642](https://github.com/tuna-os/tunaOS/issues/5642))"
area: "desktop"
legacy_row: 143
---

# `docs/MATRIX-STATUS.md` shows `desktop` and `no_silent_omissions` as `digest-mismatch` …

**Symptom:** `docs/MATRIX-STATUS.md` shows `desktop` and `no_silent_omissions` as `digest-mismatch` against an older Desktop Contract Sweep, although the build that promoted the image passed its own `Desktop contract` job. In that job, `Resolve tested platform digest` shows success (it has `continue-on-error`), and the step after it, `tested-digest: `, is skipped with an empty name. The step log has `level=fatal msg="get credentials: reading JSON file \"/run/user/1001/containers/auth.json\": ... permission denied"` (run 48073096053, job 147546403367, [#5642](https://github.com/tuna-os/tunaOS/issues/5642))

**Measured cause:** The login step of the job runs `sudo podman login`, and after it `/run/user/1001/containers/auth.json` cannot be read by the runner user. The resolve step then ran `skopeo login` as the runner user and failed. With no tested digest, `step_contract()` in `scripts/gen-matrix-status.py` returns None, and the matrix cannot use the build's verdicts. The Gate has no `sudo podman login`, so its `tested-digest:` works.

**Fix:** The step reads the index as root, as Promote does: `sudo skopeo login` and `SKOPEO: sudo skopeo`. `tests/regressions/test_issue_5642_desktop_contract_records_its_tested_digest.py` runs the step against a `skopeo` that refuses the credentials of the runner user.
