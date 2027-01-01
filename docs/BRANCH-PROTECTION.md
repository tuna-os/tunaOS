# Branch Protection & Required CI (main)

**Status**: Applied 2026-10-29: `Lint` and `Unit Tests` are required on `main`
**Tracks**: #1167 (Q4 goal — branch protection + required CI, untracked enforcement)

## Why this doc exists

#1167 flagged that branch-protection enforcement on `main` was **unverifiable**
via `GET /repos/tuna-os/tunaos/branches/main/protection` (classic API — 403 for
non-admin callers, and in fact 404 "Branch not protected" even for an admin
token, because this repo uses the newer **rulesets** API instead of classic
branch protection). This doc records what `GET
/repos/tuna-os/tunaos/rulesets` shows (verified 2026-08-13) and what
is missing.

## Current state (verified 2026-08-13)

Three rulesets exist on the repo, targeting branches:

| Ruleset | Enforcement | Rules |
|---|---|---|
| `main` (id 10437561) | **active** | `deletion`, `non_fast_forward`, `merge_queue` (grouping `ALLGREEN`), `copilot_code_review` |
| `prod branches` (id 7096492) | disabled | — |
| `Code Quality Copilot review for default branch` (id 19461730) | disabled | — |

The active `main` ruleset protects against branch deletion and force-push,
routes merges through a merge queue, and needs Copilot code review. **It
does not contain a `required_status_checks` rule or a `pull_request` (required
review count) rule.** The merge queue's `ALLGREEN` grouping strategy waits for
whatever checks a given PR happens to have — it does not itself pin down a
required-check list, so there is no enforced minimum CI signal before merge.

`bypass_actors` on the `main` ruleset include `OrganizationAdmin` (always) and
two `RepositoryRole` entries (always) — i.e., admins and elevated repo roles
can bypass every rule on this ruleset, including the merge queue. Rule-suite
history (`GET /repos/tuna-os/tunaos/rulesets/rule-suites?ref=main`) shows
several recent pushes straight to `main` with `"result": "fail"` from
`hanthor-hive-agent[bot]` (e.g. 2026-08-12T23:41 UTC) — evidence the bypass is
exercised, not just theoretically available.

## Candidate required-check list

Each required check in a ruleset is a check **context**. For GitHub Actions,
the context is the job's `name:` (`Lint`, `Unit Tests`), not the job id
(`lint`, `unit-tests`) and not the workflow name. Workflows that report on
every PR into `main` and every merge-queue entry:

| Workflow | Job id | Check context | Trigger |
|---|---|---|---|
| `lint.yml` (Lint and Check) | `lint` | `Lint` | every PR + merge queue; skipped when the PR changes only `**/*.md`, `docs/**`, `LICENSE` |
| `test.yml` (Test) | `unit-tests` | `Unit Tests` | every PR + merge queue; skipped when the PR changes none of the suite's inputs. The job reports for `test-suites` (BATS and pytest) and is skipped when both pass |

Both workflows used to filter at the workflow level (`paths` in `test.yml`,
`paths-ignore` in `lint.yml`), and neither ran on `merge_group`. A PR outside
the filter never got the check. A merge-queue entry never got it either. In
both cases, the PR or the queue waited forever.

Since #1167 each workflow triggers unconditionally on `pull_request` and
`merge_group` and decides in a `changes` job (`dorny/paths-filter`, same path
lists as before). A job skipped by its `if:` reports **Skipped**, which
satisfies a required check; merge-queue entries always run in full.
`tests/test_ci_contract.py` pins that shape. The Tuna PR image builds moved
from `test.yml` to `tuna-pr-images.yml`, because they reach the publish
credential resolver, which may not run on `merge_group`.

Other `pull_request`-triggered workflows (`iso-e2e.yml`, `just-fix.yml`,
`matrix-status.yml`, `live-iso-bootc.yml`, `validate-renovate.yaml`,
`tuna-pr-images.yml`, `actions-security.yml`) either
have workflow-level path filters for a narrow subset of PRs, so the run does not
start at all when the PR's diff cannot matter, or are advisory.
`tests/test_pr_workflow_path_filters.py` pins that those filters stay
supersets of what each workflow reads. On a PR,
`just-fix.yml` reports format drift read-only; it writes only on a push to
main (#3666). A required check that never runs blocks the PR forever. So none
of them is a safe blanket required check unless the ruleset excludes PRs that
never trigger them. `conductor-smoke.yml`, previously listed here as
an example of gating speculative code, was removed per #1158 — the ports it
smoke-checked had no packaging and were never wired into a real build.
`conductor/` itself has since been deleted under the same issue.

**Proposal**: the minimum required-status-checks list for a `main`-targeting
ruleset is `Lint` and `Unit Tests`. Broader coverage
(ISO E2E, Matrix Status) should be phased in only if their triggers are
widened to run unconditionally, or added as a separate, narrower ruleset
scoped to the paths they already filter on.

## Applied state (2026-10-29)

Ruleset 10437561 (`main`, active) now has a `required_status_checks` rule.
It names exactly `Lint` and `Unit Tests` (GitHub Actions, integration 15368).
The deletion, non-fast-forward, merge-queue and Copilot review rules stay.
Before this change, #4073 made both checks report on every pull request and
every `merge_group` entry. When a job's `if:` condition skips it, the job
reports Skipped, and Skipped satisfies the rule.

The bypass actors stay: OrganizationAdmin, the repository roles 2 and 5, and
deploy keys. With one maintainer, an emergency fix must not wait on a red
check that has no relation to it. The rule-suite history of the ruleset
records each bypass, so an admin merge is visible.

The PR that adds this section is the enforcement test (step 4). It changes
only documentation, so both checks report Skipped on the PR. The merge queue
runs them in full before it merges.

## Read again on 2026-11-29

`GET /repos/tuna-os/tunaOS/rulesets/10437561` shows the ruleset `main` as
active. Its rules are:

- `deletion` and `non_fast_forward`.
- `merge_queue`: the strategy is `ALLGREEN`. The queue builds up to 5 entries
  and merges up to 5. It waits 5 minutes for at least 1 entry. A check times
  out after 180 minutes. The merge method is `MERGE`, so every pull request
  lands as a merge commit.
- `required_status_checks`: `Lint`, `Unit Tests` and `gnome-setup series
  builds` (GitHub Actions, integration 15368). The strict policy is off.
- `copilot_code_review`, with review of drafts and of pushes off.

On merge-queue entries the context `gnome-setup series builds` comes from
`merge-queue-builds.yml`, and covers more than its name: that workflow runs
the Icefish, Snapper and Tuna image builds that the entry touches, and its
`gate` job fails the context when an Icefish or Tuna build fails. Snapper is
advisory: the queue does not wait for it. A new context name would need a
ruleset change.

The three builds do not run for an entry that holds fork code, its own or that
of an entry ahead of it, or when the queue cannot be read. A fork's pull
request builds on `pull_request` with a read-only token. A pull request of
this repository that is queued behind a fork merges without these builds. The
check runs from the entry's own workflow file, so it does not stop a fork that
edits that file: review changes under `.github/` before you queue them.

The check `gnome-setup series builds` joined the rule on 2026-11-26. The workflow
`gnome-setup-series.yml` runs on every pull request and every merge-queue
entry. When no file of the series changed, the build skips, and a skipped job
satisfies the rule. A pull request that its author last pushed before the rule
existed needs a merge of `main` to get the check.

The merge method matters for the installer. A pin in `tunaos.toml` names a
commit of another repository. A squash merge there removes the commit, and the
pin then points at nothing. The installer pull requests that move `fishermand`
into `tuna-os/installer` must land as merge commits.

This read did not include the bypass actors. The text about them above
stays as of 2026-10-29.

## Pull-request checks: cluster trial and return to GitHub (2026-12)

On 2026-12-19 the pull-request side of the required checks moved to the
tuna-os k3s cluster through Pipelines-as-Code. The checks were `tunaos-lint`,
`tunaos-unit-tests`, `tunaos-gnome-setup` and `tunaos-primary-config`. At
that time, the checks of a pull request waited 48 to 76 minutes for a
GitHub-hosted runner.

On 2026-12-21 they came back to GitHub. The rule is hybrid CI: fast gates run
on GitHub, and heavy builds stay on the cluster. On the cluster, the checks
queued behind Konflux builds. From 11:57Z to 13:14Z, PaC sent no status, so
every required check stayed `queued`.

`tunaos-unit-tests` took a median of 58 minutes and stopped at the 60-minute
timeout. On a hosted runner, `Unit Tests` takes 17 minutes and does not
queue. The repository is public, so the hosted minutes are free.

`pr.yml` is the pull-request entry workflow again. Its `changes` job
evaluates `.github/pr-filters.yml` with `scripts/ci-pr-changes.py`. When a
filter matches, it calls `lint.yml`, `test.yml` or `gnome-setup-series.yml`.
It reports the required contexts `Lint`, `Unit Tests` and `gnome-setup
series builds`. GitHub skips a context, which passes, unless the called
job failed.

The merge queue ran the three workflows on `merge_group` as before (now
`gnome-setup-series.yml` runs there through `merge-queue-builds.yml`).
Ruleset 10437561 needs the three contexts from GitHub Actions. This change
removes the `.tekton/` PipelineRuns.

One PipelineRun is back since 2026-12-22: `.tekton/actions-security.yaml` runs
`lockfile` and `zizmor` on the cluster for this repository's own pull requests
(check `Pipelines as Code CI / tunaos-actions-security`). It is not a required
context. The `lockfile` job still runs for forks, in the merge queue and on
`main`. The `zizmor` job runs on every pull request as well, because it is
required.

## Checks that run in the merge queue

A check that runs in the queue without being required costs a runner and
stops nothing. From 2026-12-15 to 2026-12-21, `Ratchet` failed 66 queue runs,
and every one of them merged (#5967). So each workflow with a `merge_group`
trigger has a row here with the context that decides the merge.
`tests/test_ci_contract.py` fails when a workflow has no row, or when a row
names a job that the workflow does not have.

| Workflow | Queue context | Required |
|---|---|---|
| `lint.yml` | `Lint` | yes |
| `test.yml` | `Unit Tests` | yes |
| `merge-queue-builds.yml` | `gnome-setup series builds` | yes |
| `ratchet.yml` | `Ratchet` | yes |
| `actions-security.yml` | `lockfile` | to add |
| `actions-security.yml` | `zizmor` | yes |

`Required` is the ruleset as read on 2026-12-30. A test cannot read the
ruleset, so update this column with each change to it.

`Ratchet`, `lockfile` and `zizmor` have no path filter, and report on every
pull request and every queue entry. On this repository's own pull requests
`lockfile` reports Skipped, which passes, because the cluster runs it there;
the queue runs it for real. `zizmor` runs on GitHub for every pull request, so
that the required check is a real result. To add `lockfile`, a ruleset
administrator opens Settings, Rules, Rulesets, `main` (10437561), Require
status checks to pass, and adds it with GitHub Actions (integration 15368) as
the source.

Two limits of `Ratchet` to know before that change:

- A count under the budget fails too. Two pull requests that each remove one
  skip both lower the budget from 42 to 41. Together they count 40, so the
  second one fails in the queue and must update its budget. The rule is in
  the `count-ratchet` action of `tuna-os/.github`, which needs an option to
  report this as a notice first.
- An unrelated label event reports a skipped `Ratchet`, and a skipped check
  counts as passed. That can hide a failure on the pull request, but not in
  the queue, where the job always runs. Only the raised-budget rule is checked
  on the pull request alone.

## Maintainer action and verification checklist

This is the remaining live-repository work for #1167. A maintainer with
ruleset-admin access should apply the proposal to the active `main` ruleset,
then record the result in the issue. The API shape is intentionally shown as a
checklist instead of embedded in CI: rulesets are repository configuration and
must not be silently changed by a code workflow.

1. Read back `GET /repos/tuna-os/tunaos/rulesets/10437561` and confirm that the
   target is `main` and enforcement is `active`.
2. Add one `required_status_checks` rule containing exactly these contexts:
   `Lint` and `Unit Tests` (integration: GitHub Actions, id 15368). Keep the
   merge-queue rule enabled.
3. Decide whether the `OrganizationAdmin` and repository-role bypass actors
   are still necessary. If they remain, document the operational exception;
   if they are removed, verify that the merge queue can still be operated by
   the normal maintainer workflow.
4. Open a small PR that triggers both jobs and confirm that the ruleset's
   rule-suite evaluation reports success before the PR can merge. A direct
   push or an admin merge is not evidence of enforcement because both can
   bypass the ruleset.
5. Re-read the ruleset and rule-suite history, capture the verification date,
   and update this document and #1167 with the observed rule and test PR.

The Q4 exit criterion is satisfied only after steps 1–5 are evidenced. The
current audit is not that evidence: it explicitly found that the
`required_status_checks` rule is absent.

## What this doc is not

This is a documentation-only audit and proposal. Applying it (adding a
`required_status_checks` rule to the `main` ruleset, or narrowing the bypass
list) is a live GitHub repo-settings change outside the scope of a code PR,
and should be made deliberately by a maintainer, not encoded here as if
already in effect.
