# Release Automation — Q4 2026

**Tracker**: [tunaOS#1186](https://github.com/tuna-os/tunaos/issues/1186)<br>
**Milestone**: Q4 2026 — Mature<br>
**Owner**: ci-maintainer

This is the definition of done for the Q4 release-automation goal. It turns
the date-based tags in [`VERSIONING.md`](VERSIONING.md) into a release process
whose omissions are visible to CI and whose published output is verifiable.

## Acceptance criteria

- **Cadence**: on its schedule, the release workflow tries the daily date-based
  release for each admitted stream. A legitimate no-build day may remain
  green. But the Releases page must fail the workflow after the configured
  freshness window of eight days (`MAX_RELEASE_AGE_DAYS`).
- **Stale SBOM**: a release is cut from the newest usable SBOM of the last
  seven days (`SBOM_LOOKBACK_DAYS`). When that SBOM is three days old or older
  (`SBOM_STALE_DAYS`), the release still publishes and the run fails. The stream
  stops when the SBOM passes seven days.
- **Asset completeness**: every non-dry-run release must contain at least one
  uploaded asset and an SPDX SBOM asset. The workflow verifies the published
  GitHub Release through the API after creation. Thus, a call of the action
  that succeeds cannot hide an empty release.
- **Fail-on-drop**: when a build ran but no usable SBOM can be found, the
  release job fails (`reason=no-sbom`). This distinguishes a dropped release
  from a legitimate no-build day and keeps the signal required by #1147.
- **Stream parity**: after the scheduled matrix, the `release-parity` job
  runs `scripts/check-release-parity.py`. The tier-1 desktop streams are
  gnome, kde, xfce, cosmic and niri. Each stream must have a release for the
  newest date that any stream has. That release must have both release cards and the
  SBOM of the stream. If one stream does not have this release, the run
  fails. When the query for build runs fails, the workflow records
  `reason=lookup-failed` and the job fails. It does not record a no-build
  day (#2550).
- **Traceability**: the release tag follows
  `<stream>-<YYYYMMDD>`, and the release summary records the stream, tag,
  source build run, and SBOM package count.

The implementation lives in
`.github/workflows/generate-changelog-release.yml`. Stream coverage and
release cadence parity remain tracked separately where a stream is not yet
admitted to the scheduled matrix.
