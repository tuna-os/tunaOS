# Cloudflare R2 cost visibility and retention

This is the maintainer runbook for the TunaOS portion of the shared Cloudflare
R2 bucket. It records what this repository writes, which paths are expected to
be retained, and the measurements to capture from Cloudflare. It intentionally
does not contain bucket names, endpoints, access keys, or guessed prices.

Issue: [#1618](https://github.com/tuna-os/tunaos/issues/1618)

Since 2026-12-11 no workflow step here uses the R2 secrets or rclone:
`prune-r2.yml` is gone, and the owner empties the ISO and screenshot objects by
hand. Image builds still read the package repositories at `repo.tunaos.org`,
which the tunaos-packages Worker serves from R2, so keep those paths until they
move. The rest of this page is history.

## Monthly visibility check

An organization owner with Cloudflare billing access should record these values
for the previous calendar month, then attach the export or dashboard link to
the issue or the operations log:

| Metric | Cloudflare source | Required breakdown |
| --- | --- | --- |
| Stored data, GB-month | R2 dashboard → Storage | bucket, then `live-isos/` and `screenshots/` where available |
| Class A operations | R2 dashboard → Operations | PUT/COPY, LIST, and DELETE; identify the largest producer |
| Class B operations | R2 dashboard → Operations | GET/HEAD; separate public downloads from CI reads if available |
| Egress | R2 dashboard → Egress | confirm the R2 free-egress assumption for the account and traffic path |
| Object count | R2 usage or an authenticated inventory | `live-isos/`, `screenshots/`, and any unexpected top-level prefix |

The retention job can measure two of these rows without the dashboard: stored
bytes and object count. The CI credentials of the job can read these values.
On each scheduled run, `prune-r2.yml` writes an inventory table to its run
summary. The table shows each top-level prefix in the bucket, its object
count, its size, and the retention rule for it. Operation counts and egress
still need the dashboard. The S3 API does not report these values.

The table lists all prefixes in the bucket, not only the two prefixes that
this repository prunes. A prefix without an owner in the table is an open
question for items 2-4 of the issue.

Record the measurement date, billing period, bucket, account, and dashboard
currency/units. Do not infer cost from object count alone: package-repository
syncs can be operation-heavy while ISOs and screenshots are storage-heavy.

## TunaOS write inventory

| Prefix | Writers in this repository | Intended retention | Owner/action |
| --- | --- | --- | --- |
| `live-isos/` | None. No job uploads R2 ISOs since #5544; the old objects stay for retention | 14 days for dated objects; `*-latest` objects are live pointers | `prune-r2.yml`; verify the scheduled job is succeeding |
| `screenshots/` | None. The screenshot workflows publish only to the `screenshots` GitHub Release (docs/SCREENSHOT-RELEASE.md). | Frozen: no workflow updates these objects; dated copies expire after 60 days | `prune-r2.yml` |

Nothing writes `live-isos/` now. The old objects remain until the retention job
removes the dated ones. `docs/r2-exit.md` records why the project stopped the ISO uploads to R2.

The names above are logical prefixes. The configured bucket comes from the
`R2_BUCKET` secret and must be resolved only in the Cloudflare/GitHub settings
that authorized maintainers can access.

The R2 retention workflow is deliberately independent of ISO uploads. A
failed or manually skipped build must not also skip the cleanup. Use its
dry-run mode after you change a prefix or age threshold. Inspect the listed
deletion set before you start a destructive run.

### What a variant build writes

Nothing in R2. No workflow uploads a live ISO to `live-isos/` any more.
Users get media from GHCR, through the browser builder or Escape Hatch.
A variant build still builds each ISO, boots it and signs its checksum.
It keeps the signed checksum and the e2e evidence as workflow artifacts.

The old uploads wrote each ISO twice: a dated object, then the `*-latest`
pointer. Those objects stay in the bucket, frozen. `prune-r2.yml` still
deletes the dated objects as they age, and it keeps every `*-latest` pointer.
To stop all R2 cost, an admin must empty or delete the bucket by hand.

## Retention safety rules

- Never delete `*-latest` objects as part of dated-object cleanup; download
  documentation and smoke tests use those stable names.
- Write that rule as `*-latest*`. Do not write a pattern for each extension.
  Non-amd64 ISOs use a different pointer name:
  `<variant>-<flavor>-latest-<arch>.iso` (#1378). The old exclude
  `*-latest.iso*` did not match this name. Thus the prune could delete the
  arm64 pointer and its two sidecars.
  `tests/test_r2_retention_never_deletes_a_latest_pointer.py` reads the pointer
  names from the upload workflows. Then it applies the prune filters to them.
  A new pointer shape gets the same test automatically.
- Keep ISO sidecars (`.sha256` and `.sigstore.json`) with their dated ISO. A
  sidecar without its ISO is not useful evidence or a usable download.
- Prefer a dry run and a bounded age threshold before changing a cleanup job.
- Treat an unknown top-level prefix as an ownership question, not as disposable
  data. Identify its writer and consumer before deleting it.
- A Cloudflare bucket deletion or account-level lifecycle rule needs an
  owner with dashboard access; this repository cannot prove that `tunaosdev`
  is unused or safely delete it.

## Follow-up outside this repository

This runbook covers only TunaOS workflows. The same inventory must be completed
for `tunaos-packages`, `tromso`, `brussels`, and the tacklebox repositories.
In particular, package-repository `rclone sync` calls should be compared by
Class A operation volume before anyone changes the distribution architecture.
Provider migration is a separate decision and should not be proposed from
storage estimates alone; retention and operation patterns must be measured
first.
