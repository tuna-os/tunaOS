# Agent Guidelines for TunaOS

> The authoritative agent guide lives at [`docs/AGENT_GUIDE.md`](docs/AGENT_GUIDE.md). Read that file for complete architecture, setup, and troubleshooting.

## Spec-driven work (Spektacular)

tunaOS plans larger changes with [Spektacular](https://github.com/hivecommons/spektacular)
([RFC 011](docs/rfc/rfc011-spektacular.md)). Use it by the size of the change:

| Change | Spektacular |
|---|---|
| Needs an RFC under [RFC-PROCESS.md](docs/RFC-PROCESS.md) | Required: spec and plan |
| Touches more than one area, or ports work between branches | Recommended |
| A single script fix or manifest edit | Not needed |

- **Start.** In Claude Code, use the `spek-new`, `spek-plan` and `spek-implement`
  skills in `.claude/skills/`. Other agents drive the same state machines with
  `spektacular spec|plan|implement`. Run `spektacular version check` first; the
  pinned version is `spektacular` in `image-versions.yaml`.
- **Knowledge.** `.spektacular/knowledge/` loads into every plan. When you find a
  new gotcha or convention, add it with `spektacular knowledge write` and cite the
  file it comes from. A stale entry is worse than none.
- **Tests.** The `test` and `verify` steps suggest Go tooling (`*_test.go`,
  `make test`). Ignore that: tunaOS tests with `just check`, `tests/bats/` and
  `tests/` (pytest), as the rest of this file says.
- **No person present.** Several steps wait for a user to confirm. When you run
  alone, approve the step yourself, record that in the plan's working context,
  and say so in the PR.
- **Where the code is.** This repository. `.spektacular/` is its project folder,
  not a separate project.
- **Worked example.** `.spektacular/specs/` and `.spektacular/plans/` hold the
  #1893 spec and plan (PR #2682).

## Quick Reference

```bash
just fix && just check   # format + validate (mandatory before every commit)
just test                # bats + pytest (same as CI)
just ci                  # the whole PR gate locally: check + CI contract + test
just build yellowfin gnome  # build a single flavor
just --list              # show all available commands
```

## Architecture (July 2026)

The build system is **manifest-driven**. Desktop profiles live in `tunaos.toml`:

```
tunaos.toml [desktops.*]  →  manifests/desktops/*.yaml (generated)  →  install-desktop.sh  →  image
```

Key scripts:
- `scripts/resolve-flavor.sh` — flavor → build params (tested: 18 bats cases)
- `scripts/resolve-image.sh` — consolidated image ref lookups
- `scripts/build-image-inner.sh` — the build engine (env-var driven)
- `build_scripts/desktop/install-desktop.sh` — generic DE installer
- `build_scripts/lib.sh` — shared library facade; platform detection lives in `build_scripts/lib/platform.sh` (explicit `tunaos_detect_platform`), package adapters/retries/wishlist in `build_scripts/lib/packages.sh`
- `build_scripts/README.md` — naming scheme (dirs = code path, numbers = phase order)

Containerfiles:
- `Containerfile.el10` — RPM-family base + desktop stages
- `Containerfile.overlay` — HWE/nvidia parameterized layer
- `Containerfile.ubuntu` — Ubuntu bootcification
- `Containerfile.debian` — Debian bootcification
- `Containerfile.arch`, `.gentoo`, `.opensuse` — other base families

Build pipeline: [`docs/PIPELINE.md`](docs/PIPELINE.md)

### Know your base before reasoning about its packages

Variants do not all behave like the distro their version strings suggest.
The one that has burned the most time:

**hummingbird is NOT Fedora 43 and NOT EL10.** It is a rolling,
security-hardened fork tracking **Fedora Rawhide** (Red Hat's Project
Hummingbird, zero-CVE), on the ARK kernel, and it **ships no desktop
environment by design**. Its `.fc43` dist tags are Rawhide's numbering, not
evidence of Fedora 43 — a trap that has produced confidently wrong diagnoses
more than once, including attributing its empty desktop to a package loss in a
repository it does not even read.

Read [`docs/HUMMINGBIRD.md`](docs/HUMMINGBIRD.md) before filing a packaging
issue, blaming a build failure on a missing package, or assuming a Fedora
package set is available. Since 2026-09-02 `hummingbird:gnome` takes the GNOME
stack from `projectbluefin/utah-packages` (digest-pinned OCI repo, see
`image-versions.yaml`), and only the rest from `repo.tunaos.org/hummingbird`. **Measure the index instead of inferring it** —
repodata is public and small:

```bash
curl -s https://repo.tunaos.org/hummingbird/20251124-x86_64/repodata/repomd.xml
# then fetch the primary.xml.gz it names and grep for <name>PKG</name>
```

## Adding a Desktop

Add a `[desktops.<name>]` profile to `tunaos.toml`, a Containerfile stage and a
flavor. `python3 scripts/config.py generate` writes `manifests/desktops/*.yaml`.
Git ignores those files, so do not edit them. See
[`docs/ROLL_YOUR_OWN.md`](docs/ROLL_YOUR_OWN.md#going-deeper-adding-a-desktop).

When you add or remove a variant or a flavor, refresh the build-health list and
feed, and open a tuna-os/docs PR for its copy of the list (#5986):

```bash
python3 scripts/contracts/targets.py --output schemas/build-health-required.json
scripts/gen-build-health.py   # needs an authenticated gh for the run details
```

## PR quality contract

Six rules, each one written because a real agent PR broke it and the break
was measured. A PR that violates one of these gets closed, not reviewed.

1. **Run what you claim to fix, and paste the result.** A PR titled
   "restore green main" must contain the passing test output for the tests
   that were red. #1828 fixed some occurrences of an escaping bug, missed
   others, never ran the test suite it claimed to restore — the suite was
   still red with the patch applied, and the PR was closed as superseded.
2. **Verify the external claim in the PR body.** A one-line transport or
   pin change still needs its one line of evidence (the curl, the resolved
   URL, the closing run link). #1852 was a correct https switch that a
   reviewer had to re-derive from scratch because the body carried no
   verification.
3. **Derive status, never transcribe it.** Any table of current state
   (what's published, what passes, what's listed where) must be emitted by
   a script the repo runs on a schedule, or it is stale the day it merges.
   This is the repo's core convention: `MATRIX-STATUS.md`, the README
   matrix, and `matrix-provenance.json` are all generated. #1814 hand-copied
   a 40-row live-data table into a committed doc and had to end with
   "re-check the sources when a cell looks stale" — that sentence is the
   anti-pattern naming itself.
4. **Check main and open PRs before diagnosing or fixing.** This repo
   merges several PRs a day; the bug you measured yesterday may be fixed,
   moved, or being fixed. #1725's recommendation had already landed via
   another PR by the time it was filed; #1828 raced a fix that was already
   further along. `git log --oneline -20` and a PR-list search cost a
   minute; a stale PR costs a review cycle.
5. **Rebase before opening.** A PR based days behind main is reviewed
   against a repo that no longer exists. If the base moved under you while
   the PR was open, rebase and re-run rule 1 — the merge queue tests the
   merge result, and "it passed on my old base" is not evidence.
6. **Leave the docs better than you found them, in the same PR.** Every PR
   that diagnoses something writes what it learned down where the next
   person will hit it — a file `docs/ci-troubleshooting/failures/<issue-or-date>-<slug>.md`
   for anything that cost you a debugging cycle, and a line here when the
   lesson generalises past one bug. Add the file; never edit
   `failure-catalog.md` or commit an index, or two PRs that each add one
   conflict (#5968; `failure-catalog.md` says how). The file states the
   SYMPTOM someone would search for, the measured CAUSE, and the FIX; an entry that only says what
   changed is a changelog entry, not a troubleshooting entry. Doing this
   later means not doing it: the detail that makes an entry useful is the
   command output you had in front of you at the time, and it is gone by
   the next session.

Evidence style, for anything you write into the repo (comments, docs,
commit messages): state the constraint and the measured run/log that proves
it, not the narrative of how you found it. Every load-bearing comment in
`build_scripts/` follows this shape — match it.

Two further conventions, adopted from Hive (#2250):

- **An incident is fixed when a test proves it cannot silently recur.** A
  fix for a bug that shipped an unusable or wrongly-promoted image lands
  with a regression test in `tests/regressions/test_issue_<N>_*.py`
  (see that directory's README). "Fixed the script" without the test is
  half a PR.
- **A gate that is declared is a gate that runs.** If you move, rename, or
  add a job that asserts a green criterion, update its `gates` block in
  `.github/green-criteria.yml`; `tests/test_ci_contract.py` fails when the
  contract and the workflows disagree, and `just test-contract` runs it
  locally.

Six more, each measured while fixing the live-ISO and install path
(rows 33-40 of the old catalog, `docs/ci-troubleshooting/failures/row-033-*.md` to `row-040-*.md`, carry the evidence):

- **A permanently-red check is a dead gate, not a known issue.** A check
  that always says the same thing cannot report a regression. Three
  assertions in `build_scripts/checks/e2e-runtime-checks.sh` were red on
  every run, on every flavor, for reasons unrelated to what they claimed to
  test: `graphical.target is active` asserted from inside that target's own
  startup transaction, the unit-graph gate failed on upstream units we do
  not ship plus a man-page check on an image that strips man pages, and the
  SSH host-key assertion fired on images that deliberately ship sshd
  disabled. Each had been passed over as background noise for months. When
  you see a failure that "always fails", that is the bug.
- **A boot job cannot wait for its own transaction.** The runtime check
  saw `starting` before its oneshot exited (#2756). Sample valid manager
  states without claiming a settled desktop; reject broken and unknown states.
- **Being invoked is not being reached.** A guard placed after an early
  `exit 0` runs on nothing. `40-services.sh` has three package-manager
  paths and the first two end in `exit 0`; a login-banner guard added at
  the end of the file therefore ran on dnf images ONLY — silently never on
  Arch, which is the variant the bug was measured on. A test asserted all
  six Containerfiles *invoke* the script, which was true and not
  sufficient. Assert the line number precedes the first `exit`, or assert
  the effect in a built image.
- **Load the data the desktop uses.** The GNOME binary passed the contract
  without its schema RPM (Yellowfin, #2750). Query the compiled schema with
  GLib. The XML can exist without a compiled schema.
- **Test the last writer.** Desktop selection can pass and still be overwritten
  by `90-image-info.sh` or an overlay file copy (PR #3465). Run the final writer
  sequence too; preserve explicit fork branding after stock selection.
- **Verify a fix in the built artifact, not in the source tree.** The guard
  above was present in the script, committed, reviewed and merged, and
  absent from every image. `just build` then `podman run --rm <image>` to
  check the thing happened costs one command and is the only
  evidence that counts.
- **A test that fails only on developer machines is not automatically
  environment noise.** Ten `test_lib.bats` OS-detection cases failed
  locally and passed in CI. The cause was a real defect: `lib.sh` assigned
  `jq`'s `%_dbpath`-style lookup straight into `BASE_IMAGE`, so an
  `image-info.json` that exists without a `base-image` key set it to the
  empty string and destroyed the caller's value. CI never saw it because
  the file only exists on ublue-derived hosts. Dismissing those failures
  three times cost more than reading one of them would have.
- **Guard a path before you destroy it.** `readlink -f ""` does not fail —
  it returns `$PWD`. `rawhide_rpmdb_probe` resolved an empty `%_dbpath`
  that way and ran `cp -a "$PWD" ...` then `rm -rf "$PWD"`, with the delete
  NOT conditional on the copy succeeding. On a nearly full disk the copy
  failed, the delete did not, and a full `bats` run destroyed a checkout of
  this repository. Refuse empty and non-absolute paths before resolving
  them, refuse `/` and `$PWD` after, and never `rm -rf` on the strength of
  a `cp` you did not check.
- **A detection default is a silent fallback.** `customize-live.sh` used to
  default `DESKTOP=gnome` (it now matches GNOME positively and exits on an
  unknown image, #2536), so a Pantheon image matched no branch, was treated as
  GNOME, and received GDM autologin — into an image whose only display
  manager is LightDM. `liveuser` existed; nothing logged it in; the ISO
  booted to a black screen. An unrecognised input did not fail loudly, it
  became the default, and every downstream assumption followed from the
  wrong answer. When a default exists, test the unrecognised case
  explicitly.
- Change bootstrap versions and their checksums together. Verify the actual
  versioned release bytes; tests that duplicate old pins do not verify a new release.

## Contribution policy

Follow [commit identity](CONTRIBUTING.md#commit-identity). DCO sign-off is
optional for all commits, including automatic merges. Do not manufacture
attestations, add another contributor's sign-off, or block work on a missing
`Signed-off-by` trailer. Preserve existing trailers and commit history.
License, attribution, security, review, and merge queue rules still apply.

### Soak-After trailer

Add the commit trailer `Soak-After: 7d` when a PR changes one of these paths:

- `build_scripts/desktop/**`
- `files/usr/bin/tunaos-luks-*`
- `files/usr/share/ublue-os/just/60-tunaos-luks.just`
- bootloader or initramfs configuration
- `system_files/**` paths that change updates: `bootc`, `rpm-ostree` or `systemd` update units

The format is `Soak-After: <N>d`, where N is 1 to 30. Put the trailer in the
commit message body, next to other trailers.

The trailer holds promotion to `:stable` for N days. Each image that contains
the commit stays on `:testing` for at least N days. The variant soak
(`soak_days`) still applies, and the longer period wins.
`scripts/promote-stable.py` reads the trailer; see
[docs/PIPELINE.md](docs/PIPELINE.md#soak-after-trailer).

## Keep docs and the website up to date

A change is not done until the docs say what it did. This holds for a change to
behavior, status, package lists, installer pages, cells, variants, flavors or
availability. Update the docs in the SAME PR. Or open a linked follow-up PR at
once and name it in the first PR. Do not wait for someone to ask.

Before you ask for review, tick each line:

- **README.** Change its generator or its source. Never edit the generated output.
- **`docs/` pages** that state the fact. The map below names them.
- **Website.** Open or update a PR in [tuna-os/docs](https://github.com/tuna-os/docs).
- **`tunaos.toml`.** Make its facts match the docs, and the docs match it.
- **Pictures.** Replace any picture that shows an old screen (see Pictures below).

Where each fact lives:

| Fact | Where |
|---|---|
| Variants, flavors, cells, `promoted` status, `fisherman_ref`, `frontend_ref` | `tunaos.toml` |
| README matrix, `docs/MATRIX-STATUS.md`, `matrix-provenance.json` | Generated by `scripts/gen-matrix-status.py`. The `Update README build status` workflow lands it. |
| `docs/build-health.json` (the tunaos.org/build-health feed) | Generated by `scripts/gen-build-health.py` in the `Matrix Status` workflow. `scripts/contracts/targets.py` derives its target list from `tunaos.toml`. tuna-os/docs keeps copies of the list and the schemas; change both repositories together. |
| What has a run id, and what has none | `docs/WHAT-WE-CAN-PROVE.md` (evidence table) |
| Installer retirement, siblings standard and table | `installer-medium/docs/retire-path.md` |
| Installer frontends and their pictures | `docs/INSTALLER-FRONTENDS.md`, `docs/INSTALLER_SCREENSHOTS.md` |
| Snapper: design and status (and the retired Ubuntu Core Desktop image) | `docs/UBUNTU-CORE-DESKTOP.md` |
| TunaOS System | `docs/SYSTEM-GUI.md` |
| Website front-page grid | `src/data/experience.ts` in tuna-os/docs |
| Website test standard and status | `docs/validation.mdx` in tuna-os/docs |
| Status block of one variant | The "Installer test status" section of `docs/<variant>.md` in tuna-os/docs |
| Siblings on the website | `docs/siblings.md` in tuna-os/docs |
| Install guide and its pictures | `docs/install-guide/` and `static/img/guide/` in tuna-os/docs |

If you cannot find a page, run `git grep` for the cell id, the variant name or the
old value in both repositories. Fix every hit.

### No ISO downloads

TunaOS publishes no ISO, raw or disk image. Users build install media in the
browser (iso.tunaos.org) or in Escape Hatch, from the images on GHCR. Never add
an ISO download, or text that promises one. ISOs that CI builds for tests are fine.

### Pictures

When a screen changes, take the guide pictures again from the e2e run. This holds
for the installer frontends, the desktops, first boot, Media Writer and TunaOS
System. Replace the old files in tuna-os/docs. Never leave a picture that shows an
old screen or the wrong thing. Open each new picture and look at it first.

### Install guide

The guide in tuna-os/docs is for people who have never used a terminal. Its rules
are in the AGENTS.md of that repository. In short: plain words, no terminal word
anywhere, a picture for each step, and a calm tone. Read that file before you edit
a guide page.

### Evidence

- A stage or a claim counts only with a run id and with pictures that you opened.
- Mark each unproven item as unproven on every public page that names it.
- A frontend that CI builds from `frontend_ref` is an "unmerged frontend (sha)
  built in tunaOS CI". It is never evidence for a promotion.
- Keep the desktop standard in step with its two summaries: `docs/validation.mdx`
  in tuna-os/docs and `installer-medium/docs/retire-path.md`. Do the same for the
  siblings standard.
- Use these words for status: "proven", "unproven" and "not run". Do not soften them.

## Program rules

These rules came from the installer and desktop program. They stay in force.

- **A publish needs the owner's OK.** Ask for each request. This covers a
  `build-*.yml` run, a dispatch that pushes images, and a Flatpak publish.
- **Image installer runs.** Dispatch `image-installer.yml` with `publish=false`.
- **Hosted runners first.** Use a GPU pod only with evidence that a hosted runner
  cannot do the job.
- **Checks and history.** Never bypass a check. Never force-push. Merge through the
  merge queue. To update a branch, merge main into it.
- **Off limits.** Do not touch secrets, environments, Secure Boot keys or package
  visibility.
- **Other organizations.** Never post to one. Write the upstream draft in a drafts
  folder and give it to the owner.
- **Tests.** A test must not pin the text of a sentence. Test the fact.
- **fishermand.** Its home is [tuna-os/installer](https://github.com/tuna-os/installer).
  The old tuna-os/fisherman repository is read-only. Merge a move PR as a merge commit.
  A squash drops the pinned commit, and the pin then points at nothing.
- **Harness.** The shared installer harness is `scripts/installer-e2e` in this repository.

### Where the state lives

Do not use a folder on one machine as the source of truth. Other machines do not
have it. Use the pages in the repository (`docs/WHAT-WE-CAN-PROVE.md`,
`installer-medium/docs/retire-path.md`) and the GitHub issues and PRs. The pictures
of a run are large. Keep them out of git. Name the run id and where the pictures
are kept in the PR.

## Agent Skills

- A parser import is a grammar choice. Use the reviewed parser on every host;
  do not let a newer standard library accept a different config language.
  `tests/test_config_parser.py` checks setup, backend version and parse limits.

- A missing binary path can be a package layout difference. Inspect the target
  repository filelists before softening a check; Hyperscale places Asahi
  diagnostics in `/usr/sbin` (#1411).

### Issue tracker
GitHub Issues for `tuna-os/tunaos`, operated via `gh` CLI.
Compare exact titles before you update an issue from search results;
full-text search sent a GNOME failure to the COSMIC issue (#1734, run 37453199979).

### Triage labels
`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`.

For retained ISO media, preserve the GitHub receipt/archive anchor.
Use the explicit branch for R2 media; never invent an archive member for R2 bytes.
The negative fixtures in `tests/test_iso_retained_media_transport.py` distinguish
byte consistency from trust in API freshness and producer authentication.

- Bound package acquisition separately from installation. Runner download timeouts
  must never kill dpkg; `scripts/setup-runner-podman.py` and its #3812 regression
  fixtures enforce that boundary and verify cached packages before installation.

Workflow permission checks live in `scripts/check-workflow-permissions.py`.
Jobs can inherit an explicit workflow baseline; a job map alone leaves other
jobs dependent on repository defaults. See `docs/CI-WORKFLOW-PUBLISHING.md`
for the organization audit and caller/callee permission constraints.

## Working alongside Hive

Hive is an automated agent fleet that claims issues labelled
`stage/010-actionable` + `approved-direction` in this repository. If you are
an agent other than Hive, feed and unblock that pipeline; do not run a
parallel one. Canonical guidance:
<https://github.com/tuna-os/.github/blob/main/AGENTS.md#working-alongside-hive>

- Do not make or open a PR for a `stage/010-actionable` +
  `approved-direction` issue unless James explicitly directs you to. Skip
  anything with a live `hive:claim`, `stage/020-claimed`, or
  `stage/030-pr-in-progress`.
- Shape Hive-ready issues (problem, evidence, scope, acceptance checklist),
  not parallel PRs. Never add `approved-direction` to your own filings:
  that is a human signal.
- An open PR for an issue locks Hive out of it
  (`stage/040-covered-by-pr`), even if red or abandoned. Land it promptly
  or close it and release the issue. Resolve each review thread promptly.
- Be CI-light: never re-run a full suite to check greenness (cancelled
  ≠ failed); do not push no-op updates; batch related changes.
- Label honestly (`epic` is never-claim; `stage/045-needs-decision`
  parks for a maintainer ruling) and don't strip Hive's `stage/*`,
  `agent/*`, or `hive/*` labels.
- Security-sensitive work (auth, crypto, canonicalisation,
  account-recovery, sec-check findings) stays human-gated: shape the
  issue, flag the risk, and stop.
