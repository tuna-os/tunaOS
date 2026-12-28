---
symptom: "Every `Attest SBOM` job fails after 10 minutes with `Post \"https://rekor.sigstore.dev/api/v1/log/entries\": giving up after 2 attempt(s): status 502` and `SIGSTORE_OUTAGE`, on every variant and on the automatic re-run. It looks like a Rekor outage (#2671), but `Sign` passes against the same log in the same minutes: Build Albacore 35970880514 had 17/17 Sign passed and 17/17 Attest SBOM failed"
area: "signing"
legacy_row: 51
---

# Every `Attest SBOM` job fails after 10 minutes with …

**Symptom:** Every `Attest SBOM` job fails after 10 minutes with `Post "https://rekor.sigstore.dev/api/v1/log/entries": giving up after 2 attempt(s): status 502` and `SIGSTORE_OUTAGE`, on every variant and on the automatic re-run. It looks like a Rekor outage (#2671), but `Sign` passes against the same log in the same minutes: Build Albacore 35970880514 had 17/17 Sign passed and 17/17 Attest SBOM failed

**Root cause:** **The request is too large, and Rekor is not down.** rekor.sigstore.dev refuses a request body over 24 MiB with a bare 502 page. Measured 2026-09-25: a 24117352-byte POST to `/api/v1/log/entries` got a 400 from Rekor, and a 25165928-byte POST got the 502. Syft's SPDX output has one `files` entry and one `CONTAINS` relationship for each file that a package owns. The bonito base-rawhide SBOM was 37.9 MB, and kde-nvidia-rawhide was 122.7 MB, and `cosign attest` sends the predicate base64-encoded. No SBOM attestation passed in any scheduled Build Yellowfin run from 2026-08-14 to 2026-09-18. `cosign-retry.sh` reads a 502 from a Sigstore host as an outage, so each image used the 10m budget, and `rerun-infra-failures.yml` re-ran a job that cannot pass. In the same runs, an `Upload SBOM` DNS failure (job 107608521404) failed build_push, and niri-hwe's Sign, Gate and Promote were skipped

**Fix:** `attest-sbom.yml` attests a package-level SBOM, made by `.github/scripts/sbom-for-rekor.sh`. The script removes the per-file entries and their relationships, sets `filesAnalyzed` to false and removes `packageVerificationCode`: 37.9 MB becomes 3.5 MB, and 122.7 MB becomes 7.5 MB, with all packages kept. An SBOM that is still over `REKOR_PREDICATE_MAX_BYTES` (10 MiB) fails with its size and without `SIGSTORE_OUTAGE`. `Upload SBOM` is `continue-on-error`, like `Generate SBOM` (#1796). `tests/regressions/test_issue_2697_sbom_attestation_fits_the_transparency_log.py` (#2697). **Before you call a Sigstore 502 an outage, check if `Sign` passed in the same run.** If it did, the log is up, and the request is the problem
