---
symptom: "A `Manifest` job fails at \"Install dependencies\" in the `cgr.dev/chainguard/wolfi-base` container with `ERROR: libgpg-error-1.61-r3: Permission denied`, then `N errors; ... MiB in M packages` and exit N. The packages differ on every run: `linux-pam` and `libgpg-error` (bonito-rawhide base, run 36046888245), `bash`, `libkrun`, `libstdc++`, `netavark` and `gpg-agent` (flounder-sid kde, run 36083457907). When it hits `base`, stage 2 is skipped and every stage-2 ISO stops at the provenance gate"
area: "installer"
legacy_row: 50
---

# A `Manifest` job fails at "Install dependencies" in the `cgr.dev/chainguard/wolfi-base` …

**Symptom:** A `Manifest` job fails at "Install dependencies" in the `cgr.dev/chainguard/wolfi-base` container with `ERROR: libgpg-error-1.61-r3: Permission denied`, then `N errors; ... MiB in M packages` and exit N. The packages differ on every run: `linux-pam` and `libgpg-error` (bonito-rawhide base, run 36046888245), `bash`, `libkrun`, `libstdc++`, `netavark` and `gpg-agent` (flounder-sid kde, run 36083457907). When it hits `base`, stage 2 is skipped and every stage-2 ISO stops at the provenance gate

**Root cause:** **No file permission is involved.** apk-tools 2.14.10 reports an HTTP 401/403 on a package download as `EACCES`, so the log says `Permission denied`. Each refused package errors 50-90 ms after its `Installing` line, and a real download takes 300-400 ms. Every package fetch from `apk.cgr.dev` is a 303 redirect to a presigned Cloudflare R2 URL, and sometimes one request is refused. Measured with the pinned image digest against a local repository: a 403 or 401 prints `Permission denied`, a 404 prints `package mentioned in index not found`, and a 502 prints `remote server returned error`. The step ran one bare `apk add`, so one refusal failed the job

**Fix:** The step retries `apk update && apk add` up to 4 times, with 5, 10 and 15 s pauses. A second `apk add` fetches only the packages that the first one did not install: against a repository that refused 25% of package fetches once each, the first attempt ended `19 errors` and the second ended `OK: 267 MiB in 90 packages`. `tests/regressions/test_issue_2693_manifest_apk_install_retries_a_refused_download.py` runs the step's own shell against a stub apk (#2693). **Read an apk `Permission denied` as an HTTP refusal first**, especially when it names a different package on each run
