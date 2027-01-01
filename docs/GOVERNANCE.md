# Community Governance Model

**Status**: Active | **Tracks**: #1168 (Q4 goal — Community governance model)

## Roles and Authority

1. **Contributor**: Submits PRs, opens issues.
2. **Reviewer/Triage**: Can review PRs, label issues, and run initial triage.
3. **Maintainer**: Has review and merge authority, sets project direction.
4. **Project Lead**: Final escalation point for lazy-consensus disputes.

## Access and Grants

| Role | Repository access | What it takes |
|---|---|---|
| Contributor | None. Work goes through a fork and a PR | Nothing. Anyone can open an issue or a PR |
| Reviewer/Triage | GitHub triage role | Six or more weeks of merged work, with bugs reproduced, fixes tested and other contributors' work reviewed |
| Maintainer | GitHub write role and an entry in `CODEOWNERS` | Sustained review and support work |
| Project Lead | Administers the organization | James Reilly ([@hanthor](https://github.com/hanthor)) |

The Project Lead decides each grant. Time or a count of PRs alone does not
earn one. A grant is recorded in a PR to [MAINTAINERS.md](../MAINTAINERS.md).

## Contribution Ladder

The [community ladder](COMMUNITY.md#contribution-ladder) describes what people
do at each level, from compute donor and tester to core maintainer, and how to
start. These pages say how to move along it:

- [Your first PR](CONTRIBUTOR-FIRST-PR.md), for a new contributor.
- [Contributor roadmap](CONTRIBUTOR-ROADMAP.md), from a first fix to maintainer candidate.
- [Mentorship ladder](CONTRIBUTING-ADVANCED.md#mentorship-ladder), for voluntary pairing and review practice.

No level gives a title or repository access automatically. Maintainers keep
review and merge authority, and contributors do not merge their own PRs.
[MAINTAINERS.md](../MAINTAINERS.md) lists who holds that authority now.

## Decision Process

We use a **lazy-consensus** model. When someone proposes a PR or RFC and nobody raises an objection within 72 hours, we consider it approved. This applies only if CI passes and the change meets our guidelines. If objections arise, the participants must resolve them through discussion. If they cannot reach consensus, the Project Lead resolves the dispute.

## RFC Lifecycle Integration

Major architectural changes must go through an RFC process.
- Draft an RFC document.
- Open a PR for the RFC.
- Lazy-consensus applies for adoption.

## Per-Repo CODEOWNERS Policy

Each repository must have a `CODEOWNERS` file that names who reviews specific
paths. A change to a listed path asks its owner for review. In
`tuna-os/tunaos`, GitHub does not require that approval: a change merges
through the merge queue when the required checks pass.
