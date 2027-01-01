# ADR 0021: Do not adopt dispat for CI time savings

- Status: accepted when this record merges (decision: **reject**)
- Date: 2027-01-01
- Issue: [#6379](https://github.com/tuna-os/tunaOS/issues/6379)
- Evaluated: [yohimik/dispat](https://github.com/yohimik/dispat) at commit `75207c36`

## Question

> investigate dispat and see if it save CI time and if it will help us

## What dispat is

dispat reads Conventional Commits, computes package versions, and runs your own
build and publish commands for the changed packages in dependency order. It
records each publication as a Git tag, and a rerun finishes the packages that
have none. It does not make a build faster. Its
[README](https://github.com/yohimik/dispat/blob/75207c36/README.md) leaves
build speed to the caches the build already uses.

## Feature map

| dispat feature | What tunaOS does today | Fit |
|---|---|---|
| Versions from commits | Date tags ([ADR 0006](0006-date-based-versioning.md)); no SemVer | Conflicts. ADR 0006 rejected a version number for a continuous rebuild. |
| Changed-package planning | The PR cell selector ([PIPELINE.md](../PIPELINE.md#pr-canary-cells-tuna-2)) selects cells by changed path and config table, and builds fewer cells on a later push | Duplicates it. The selector's exceptions (which `tunaos.toml` tables and scripts a build reads) would have to be written again. |
| Release only what commits changed | Nightly builds take in upstream changes that have no commit here | Conflicts. By default, only `feat`, `fix`, `perf`, `revert` and `!` commits [release a package](https://github.com/yohimik/dispat/blob/75207c36/packages/docs/docs/reference/commits.md). With no new commit there is [nothing to release](https://github.com/yohimik/dispat/blob/75207c36/packages/docs/docs/reference/commits.md#channels-and-prereleases), so a nightly would be skipped. Running every package instead (`dispat run --since all`) saves nothing. |
| Dependency-ordered build and publish | The stage DAG in `build-variant.yml` ([PIPELINE.md](../PIPELINE.md#build-stages-dag)) | Duplicates it. The matrix and its fan-out over hosted runners would have to be moved into dispat's graph. |
| Saga recovery from Git tags | `rerun-infra-failures.yml` re-runs infra failures; dated image tags and the `:testing` / `:stable` rings ([ADR 0016](0016-testing-and-stable-image-rings.md)) record what was published | Little gain. A rerun on a later day must rebuild anyway. dispat has no soak or promotion gates. |
| Publication records | Image digests and dated tags in GHCR | Adds a second record (Git tags for each package) that can disagree with the registry. |

## CI cost

These figures are from
[run 52990218505](https://github.com/tuna-os/tunaOS/actions/runs/52990218505)
of `measure-ci-cadence.yml` (`scripts/measure-ci-cadence.py`), as recorded in
[PIPELINE.md](../PIPELINE.md#scheduled-verification-cadence). They cover
scheduled runs of five workflows, 2026-12-24 to 2026-12-30:

- 1305.0 job-minutes per day in total.
- 1149.7 of them are the Sailfin, Yellowfin and Skipjack builds (322.1, 460.7
  and 366.9). The desktop contract sweep is the other 155.3.

Those are nightly rebuilds. Commit-based planning could lower them only by
skipping builds that exist to pick up upstream changes.

- What dispat would save on scheduled runs: **not measured**.
- What dispat would save on pull request runs: **not measured**.
- What the current PR cell selector saves: **not measured** (see
  [PIPELINE.md](../PIPELINE.md#cell-tiers-on-a-later-push-5857)).

## Decision

**Reject.** Do not adopt dispat, and do not run a spike.

- It addresses none of the measured cost. The cost is in running image builds,
  and dispat runs the same builds.
- A trial on CI history could only count builds that dispat would skip. Skipping
  a nightly rebuild is wrong for this project, whatever the count.
- The parts that overlap (planning, ordering, recovery) already exist and are
  tied to tunaOS gates.
- The project is young: its first commit is dated 2026-07-27, and one author
  wrote 3119 of its 3452 commits. A release tool would hold publish
  credentials.

The package repositories (such as `tuna-os/tunaos-packages`) were **not
examined**. This record makes no decision for them. A proposal there needs its
own issue in that repository.

## Look again if

tunaOS starts to release versioned packages from this repository, with
dependencies between them, on commits and not on a schedule.
