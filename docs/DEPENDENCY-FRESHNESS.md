# Dependency freshness and automerge policy

**Scope:** every repository in the `tuna-os` organization  
**Policy source:** [`tuna-os/.github`](https://github.com/tuna-os/.github)  
**Tracks:** [#1636](https://github.com/tuna-os/tunaOS/issues/1636), [#2833](https://github.com/tuna-os/tunaOS/issues/2833)

This policy keeps dependencies current. It also stops a repository from a
silent reduction of the organization's review boundary. Renovate is the
version update service. Dependabot security updates provide a second path for
advisories. Do not configure both services for routine updates.

## Required Renovate configuration

Every repository with managed dependencies must extend the shared preset:

```json
{
  "$schema": "https://docs.renovatebot.com/renovate-schema.json",
  "extends": ["local>tuna-os/.github"]
}
```

Repository configuration may add custom managers, package groups, release-age
limits, or explicit package holds. It must not automerge a `major` update. The
shared preset is the source of truth for the default rules:

| Update class | Merge rule |
|---|---|
| `minor`, `patch`, `pin`, `pinDigest`, `digest` | May automerge only after the repository's required CI and branch protections pass |
| `major` | Human review required |
| Package with a documented unsafe migration or coupled checksum | Human review required, even for a routine update |

Maintainers can make a local exception stricter than the shared policy. Its
`packageRules[].description` must name the constraint, evidence, owner, and
exit condition. Maintainers must approve a shared policy change before a repo
can weaken the rule for major updates. A local override grants no approval.

Run both checks after each change to the Renovate config:

```bash
RENOVATE_VERSION=$(yq -r '.jobs.validate.steps[] | select(.name == "Install dependencies").env.RENOVATE_VERSION' \
  .github/workflows/validate-renovate.yaml)
npx --yes --package "renovate@${RENOVATE_VERSION}" \
  renovate-config-validator --strict --no-global renovate.json
python3 scripts/check-renovate-automerge-policy.py renovate.json
```

The validator checks syntax and deprecated options. The policy
checker catches a different failure mode: valid JSON that layers a broad or
package-scoped `automerge: true` rule over major updates. Repositories created
from `tuna-os/.github/project-starter` receive the same gate. Existing
repositories must copy the gate during rollout. A template repair does not
retroactively protect them.

## Immutable-reference contract

Dependencies executed during a build or CI run use an immutable identity:

- GitHub Actions use a full commit SHA, with the release tag retained as a
  comment for reviewability.
- Container images use a digest. A tag may accompany the digest to show the
  intended release line.
- Git submodules use the reviewed commit recorded by the parent repository.
- Downloaded release artifacts use a fixed version and verified upstream
  checksum. When Renovate cannot update both values, see
  [Downloads with a checksum](#downloads-with-a-checksum).

A branch ref, mutable action tag, bare container tag, or `latest` download URL
needs a documented exception with an owner and exit condition.
A freshness bot is not a substitute for identity verification.

## Updates gated on a workflow that is not required

For some updates, the only proof is a long workflow that is not a required check.
The shared preset uses `platformAutomerge`, so GitHub merges a routine update
when the required checks pass. That merge does not wait for other workflows.
In tunaOS, these updates have this problem:

| Update | Renovate source | Proof |
|---|---|---|
| Icefish `flake.lock` | `nix` manager, `lockFileMaintenance`, weekly | Build Icefish: the image and both VM tests of each flavor |
| `canonical/ubuntu-core-desktop` commit | regex manager, `git-refs` on `desktop/26`, daily | Build Snapper: the boot gate of each desktop |
| Variant base image | regex manager on `tunaos.toml`, daily | Tuna PR images: the build of the variant's Tuna cell |

`renovate.json` sets `automerge: false` for these updates.
`renovate-gated-automerge.yml` arms auto-merge when the proof workflow
passes on the head of the PR. Then the merge queue runs the required checks.
It arms with the org's bot token: a queue entry that the Actions token adds
gets no check run, and holds every PR behind it.
The workflow does not arm a PR when one of these conditions is true:

- The PR is not from this repository.
- Renovate did not open it, and its branch is not `automation/base-image-*`.
- The PR changes a different file.
- The head of the PR moved after the run.
- A closed or merged PR of the same variant had the same base image digest.

A new push to the PR disarms auto-merge. The next run that passes arms it again.

## Variant base images

Each variant with a digest-pinned `base_image` in `tunaos.toml` has its own
Renovate PR, on the branch `renovate/base-image-<variant>`. A bad update then
holds back one variant only. The rules are at the end of `packageRules` in
`renovate.json`. When you pin the base image of a variant, add a rule for it.
A regression test fails if the rule is missing.

- A pin that a Containerfile or `image-versions.yaml` repeats moves in the same PR.
- `renovate-gated-automerge.yml` arms auto-merge when Tuna PR images passed on
  the head of the PR and the PR changes only image digests. That run builds the
  variant's Tuna cell. It does not boot every variant; the nightly gate does.
- A person merges the PRs of these variants, because that run does not prove them:
  - A held variant (`build_image = false` on its `tuna` flavor). The run is green
    but builds nothing.
  - `grouper`. Its PR also changes `snapper/Containerfile`. Check Build Snapper.
    It also needs the refresh below.
  - `flounder`. Its PR also changes the toolchain, and needs the refresh below.
- When you hold a variant, end a hold or pin a new variant, update the two branch
  lists in the workflow, for both branch prefixes.
  `tests/test_renovate_gated_automerge.py` fails until they are correct.
- The org limit of three open Renovate PRs also applies to these PRs. Merge or
  close them, or they hold back other updates.
- A `debian:trixie` (`flounder`) or `ubuntu:resolute` (`grouper`) update fails
  Unit Tests until you refresh the package observations. Run these commands in
  this order, with `--catalog debian-trixie` or `--catalog ubuntu-resolute`:

  ```sh
  python3 scripts/observe-package-base.py --catalog ubuntu-resolute --write
  python3 scripts/refresh-package-observation.py --catalog ubuntu-resolute --write
  ```

### The daily bump workflow

Renovate's limit of three open PRs and `prPriority: -1` can hold back base image
PRs for weeks. `bump-base-images.yml` runs every day (and by dispatch) and does
not have that limit.

- `scripts/bump-base-images.py --list` names the variants that the gate can prove
  and whose tag has a new digest. The new image must have every platform of the
  variant.
- The workflow opens or updates one PR per variant, on
  `automation/base-image-<variant>`. It does not arm auto-merge; the gate does.
- It does not push the same digest again.
- It does not propose a digest again after a PR with that digest was closed or
  merged, so a rejected or reverted image does not come back. This covers the
  `automation/` and `renovate/` PRs of the variant, also when the branch is
  deleted. PRs that Renovate closed itself (`- autoclosed`) do not count. To
  take such a digest after all, update the pin or merge a PR by hand.
- It does not overwrite an open PR that has commits of a person.
- The run fails when it cannot check the tag of a variant.
- Renovate can open a PR for the same update. Merge one, then close the other.
  If you close one first, the gate reads that as a rejection and does not arm
  the other.
- Without `BST_BOT_TOKEN` or `BOT_TOKEN`, the checks of its PRs do not start.

### When upstream publishes no newer image

A pin can be the newest image of its tag and still be weeks old. No pin update
helps then, so the builds of these variants update the packages of the base:

| Variant | Where | Kernel |
|---|---|---|
| `grouper`, `stingray` | `apt-get upgrade` in `Containerfile.ubuntu`, before the bootc toolchain copy | Installed from the archive, so it is current |
| `skipjack` | `dnf upgrade` in `build_scripts/10-base-packages.sh` | Upgraded with the other packages |

- After the Skipjack upgrade, `build_scripts/update-kernel-and-boot-files.sh`
  finishes the kernel and the bootloader. An upgrade alone does not:
  - It checks that one kernel is left, with matching module packages, and locks
    that version.
  - GRUB and shim are installed from the payload in `/usr/lib/bootupd/updates`.
    The compose made it, so the script makes it again and compares each file with
    the digest in the signed package.
- The NVIDIA images still get the kernel of the akmods bundle.
- The Skipjack build fails if one of these steps fails, or if the upgrade moves
  libselinux off its pin in `image-versions.yaml`.
- The upgrade includes `selinux-policy*`. The base keeps its SELinux module
  store in `/etc/selinux`, and the package writes to `/var/lib/selinux`, so
  `build_scripts/selinux-policy-store.sh` moves the new modules and compiles the
  policy. `verify-selinux-policy-store.sh` fails the build if they differ.
- Skipjack does not get every non-kernel update. The upgrade uses `--nobest`, so
  `dnf` skips a package that needs a newer libselinux than the pin. On
  2026-12-24 these were `libsemanage`, `python3-libsemanage`, `policycoreutils`,
  `python3-policycoreutils` and `policycoreutils-python-utils`. The build log
  lists the skipped packages. `--nobest` also skips a package whose dependencies
  are broken for another reason.
- CI reuses layers from a remote cache that has no time limit. The build argument
  `PACKAGE_REFRESH_WEEK` (UTC ISO year and week) is part of the cache key, so the
  upgrade runs again at least once a week. It applies to all variants of
  `Containerfile.ubuntu` and `Containerfile.el10`.
- `scripts/check-base-image-age.py` does not count these variants as old while
  their pin is the newest image of the tag. It lists them in a separate table.
- When you add an upgrade to a build that also updates the kernel, add the
  variant to `BUILD_UPDATES_BASE` in that script.

### An upgrade undoes the compose edits of a bootc base

A bootc base is composed by rpm-ostree, which edits and removes files that
packages own. An upgrade in the build writes the packaged copies back. On the
pinned `centos-bootc:stream10`, an upgrade of all packages but the kernel undid
these, among others:

| Path | The base's edit | Effect when lost |
|---|---|---|
| `file_contexts.subs_dist` | ends with `/home /var/home` | Home directories are `default_t` |
| `/usr/lib/kernel/install.conf` | `layout=ostree` | `kernel-install` uses its stock layout |
| `/usr/lib/tmpfiles.d/provision.conf` | provisions `/var/roothome/.ssh` | Root SSH keys go to the wrong path |
| `grub2` scripts and units, `tmpfiles.d/home.conf`, the `systemd-firstboot.service` link | removed | They ship again |

`build_scripts/lib/base-edits.sh` records `rpm -Va` before the upgrade and makes
the lost edits again after it. It keeps no list of files. Changed content gets
the base's copy back, so a newer package's change to that file is not applied.
A change of mode or owner only restores the mode and owner, not the content.
`*.pyc` files are left out. So are the SELinux module store and the compiled
policy (`/var/lib/selinux/*`, `/etc/selinux/*/active/*`,
`/etc/selinux/*/policy/*`). Use these functions for any other in-build upgrade
of a bootc base, and run `build_scripts/selinux-policy-store.sh` yourself after
the restore.

## Downloads with a checksum

Renovate can update a version but not the sha256 next to it. Each such download
has its own Renovate PR, on a branch `renovate/checksum-pin-*`, so a stale
checksum cannot hold back other updates.

1. Renovate opens the PR with the new version.
2. `renovate-checksum-pins.yml` runs
   `scripts/check-download-checksums.py --fix --origin --bumped-since main` and
   pushes the new checksums as a second commit.
3. The checks run on that commit. A person reads its message and merges.
   There is no automerge.

The commit message says which proof each checksum has:

| Download | Proof |
|---|---|
| chezmoi | GitHub's signature on the immutable release |
| bootc-installer | Signed build provenance of the release workflow |
| uupd unit files | Read from the signed commit of the tag. No checksum is published |
| uupd, remora, DankMaterialShell, rustup | The publisher's checksum file only. No signature exists |

A checksum file from the same release shows that the download is the published
one. It does not show that the release is good, so review those PRs with more
care.

The workflow refuses a new checksum for a version that `main` already pins. That
is a release that was published again. Find out why before you change the pin.

When you add a download with a checksum, add a `Pin` to the script and the
package to the rule in `renovate.json`. A regression test fails if one is
missing. The checksums of oras, yq, act, xfwm4 and the Gentoo tools have no
Renovate marker. Renovate does not update them, so they are not in this list.

The bootc toolchain (bootc, bootupd, ostree, composefs) also has its own PR.
Debian and Ubuntu images download the toolchain that `build-toolchain.yml`
publishes from `main`, so their builds fail on the PR that raises bootc.

## Renovate and Dependabot coordination

Renovate manages versions and digests on a schedule. Do not add Dependabot
`version-updates` for an ecosystem that Renovate manages. Keep Dependabot
security updates and alerts active. GitHub advisories trigger that path.

When both services open a PR for the same advisory:

1. Keep the PR that carries the advisory link.
2. Confirm that this PR reaches a supported fixed version. Do not close the
   security PR because a routine update exists.
3. Run the repository's test suite. Keep human review for a major update or
   migration.
4. Merge one fix, then let the other bot rebase or close its obsolete PR.
5. Record any temporary hold in the selected PR. Name an owner and unblock
   condition.

## Update cadence and queue control

Renovate may discover updates continuously. Repositories should group related
updates. Use `minimumReleaseAge` for unusually noisy or high-risk sources; do
not disable the bot. Security updates use no routine window. Treat a dependency
dashboard or config error as operational work. Restore a successful run before
you close it.

In tunaOS, `renovate-pr-age.yml` runs each day. It keeps one issue with the
label `dependencies`. The issue lists each Renovate PR that is older than
7 days. When no PR is that old, the workflow closes the issue.

## Fleet rollout checklist

For each organization repository:

- Renovate is installed and its config extends `local>tuna-os/.github`.
- The config passes both schema and automerge-policy validation in CI.
- Dependabot does not manage routine versions for the same ecosystem.
- Actions, images, submodules, and downloaded artifacts follow the immutable
  reference contract.
- Branch protection is present for every check relied upon by automerge.
- Every hold or policy exception names an owner and exit condition.

The rollout is complete only when each existing repository passes this list.
The project-starter gate protects new repositories but does not prove the
migration of older repositories.

## Health report

`renovate-health.yml` runs each Monday. It runs `scripts/renovate-health.py`,
which reads every repository of the organization and gives each active one a
status:

| Status | Meaning |
|---|---|
| halted | Renovate cannot propose updates: a config error issue is open, or the onboarding PR is not merged |
| stalled | An update PR has been open more than 14 days |
| not configured | Not a fork, and no Renovate config or activity |
| warning | The Dependency Dashboard reports a fault, or the config does not extend the org preset |

The report is in one tunaOS issue, `[deps] Renovate health across tuna-os`. The
workflow closes it when no repository is halted or stalled. The report is not
committed. Run it by hand with `python3 scripts/renovate-health.py`.

It needs only the workflow's `GITHUB_TOKEN`, so it does not see:

- Private repositories.
- Renovate's run logs, which are in the Mend developer portal. A repository that
  Mend stopped scanning shows no fault here. Check the date of its last PR.

## Monthly health check

The supply-chain owner reads the health report monthly and after a change to the
shared preset. The report does not cover these items. Check them by hand:

```bash
# Open bot queues; inspect failing checks and duplicate ecosystems
gh search prs --owner tuna-os --state open --author app/renovate
gh search prs --owner tuna-os --state open --author app/dependabot
```

Record unreviewed major updates, policy-check failures and the remediation
issue or PR. A healthy month has no halted repository and no local bypass of
major-update review. Each stale bot PR has an owner and an unblock condition.
