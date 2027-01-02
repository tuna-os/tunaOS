# Scheduled workflow policy

This applies the policy of [tuna-os/ci#29](https://github.com/tuna-os/ci/issues/29)
to this repository (#5882). `tests/test_schedule_policy.py` enforces the
concurrency and cron rules.

## Rules

- **Concurrency.** Every scheduled workflow limits its scheduled runs. A new
  group uses this form, so a push, pull request or dispatch run is never
  replaced while it waits:

  ```yaml
  concurrency:
    group: ${{ github.workflow }}-${{ github.ref }}${{ github.event_name != 'schedule' && format('-{0}', github.run_id) || '' }}
    cancel-in-progress: false
  ```

- **No cancel.** A scheduled run does not cancel a run in progress. The
  exceptions are `build-<variant>.yml` (a newer nightly supersedes the older
  one) and `iso-e2e.yml` (only the newest commit's verdict matters).
- **Reusable workflows.** Under `workflow_call`, `github.workflow` is the
  caller's name. `luks-e2e.yml` uses a literal prefix and puts its `variant` and
  `flavor` inputs in the group. Without the inputs, the matrix legs of
  `post-build-luks-e2e.yml` share a group, and GitHub keeps only one pending run.
- **Stagger.** No two crons share a minute and hour on days that can overlap.
  To move one, change the minute and keep the hour, so the order between
  workflows holds. Do not move a cron into 02-08 UTC.
- **Gate.** Skip a scheduled run for an already successful SHA only when the
  result depends solely on the checked-out commit. Use
  `tuna-os/ci/.github/workflows/reusable-schedule-gate.yml`, pinned to a commit
  SHA, with job permission `actions: read`.

## Gate decisions

No scheduled workflow is gated. Each one reads something that can change while
the SHA stays the same.

| Workflows | Not gated because the result also depends on |
|---|---|
| `build-<variant>.yml`, `build-archlinuxarm-base.yml`, `build-icefish.yml`, `live-overlay.yml` | upstream base images and package repositories |
| `arm64-boot-probe.yml`, `asahi-hw-nightly.yml`, `bootc-lifecycle.yml`, `desktop-contract-sweep.yml`, `attest-sbom.yml`, `verify-asahi.yml`, `verify-sibling-signatures.yml`, `ghcr-partial-pull-check.yml` | images in registries |
| `image-installer.yml`, `installer-screenshots.yml`, `installer-fisherman-pins.yml`, `iso-e2e.yml`, `luks-e2e.yml`, `post-build-luks-e2e.yml`, `hybrid-third-party.yml`, `weekly-desktop-screenshots.yml`, `weekly-qcow2-screenshots.yml`, `desktop-switch-vm.yml` | published images and other repositories; some dispatch inputs also narrow what a run covers |
| `negativo17-outage-proof.yml`, `check-base-image-pins.yml`, `bump-base-images.yml`, `check-download-checksums.yml`, `catalog-facts.yml`, `package-parity.yml`, `frontend-parity.yml`, `r2-dependency-report.yml`, `snapshot-upstreams.yml` | upstream registries, downloads and package indexes (the proof also needs the RPM Fusion and EPEL repositories) |
| `ci-reaper.yml`, `dead-gate-report.yml`, `graduation-check.yml`, `matrix-status.yml`, `rerun-startup-failures.yml`, `renovate-health.yml`, `renovate-pr-age.yml`, `update-build-status.yml`, `weekly-boot-report.yml` | run history, issues, pull requests or the current date |
| `adoption-metrics.yml`, `generate-changelog-release.yml`, `promote-stable.yml`, `scorecard.yml` | the current date, releases, registries or repository settings |
| `fork-simulation.yml` | GitHub state read with the run's token |
| `randomized-tests.yml` | a new random seed on each run |

## Measurement

Seven days before and after the change (#5882). Nothing is measured yet.

| Metric | Before | After |
|---|---|---|
| job-min/day | not run | not run |
| jobs/run | not run | not run |
| peak concurrent slots | not run | not run |
| wall critical path | not run | not run |
| failure rate | not run | not run |

The first three come from
[`slot-budget.py`](https://github.com/tuna-os/ci/blob/main/scripts/slot-budget.py)
in tuna-os/ci. It reads the last `--days` days, so
run it just before the merge and again seven days after, from a checkout of
tuna-os/ci. Its peak is for the
repositories named in `--repos`, on hosted runners only.

```bash
python3 scripts/slot-budget.py --repos tunaOS --days 7 --out-md slots.md
```

Wall critical path and failure rate come from the run list. Set `--created` to
each seven-day window:

```bash
gh run list --repo tuna-os/tunaos --event schedule --limit 1000 \
  --created 'YYYY-MM-DD..YYYY-MM-DD' \
  --json workflowName,conclusion,startedAt,updatedAt
```
