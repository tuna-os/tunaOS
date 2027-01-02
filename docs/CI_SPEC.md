# Unified CI/CD Workflow Specification

> The generated lane table below is current. See
> [`build-pipeline.md`](build-pipeline.md) for the deployed architecture.

<!-- BEGIN GENERATED CI LANES — scripts/gen-ci-lanes.py -->

## Executing workflow lanes

This inventory is generated from workflow triggers and `.github/green-criteria.yml`; run `scripts/gen-ci-lanes.py` after changing either. **PR-deterministic** is fast contributor feedback. **Post-merge** publishes or reacts to trusted repository events. **Scheduled** independently revalidates state and freshness.

| Workflow | Lane | Assertion | Cadence | Freshness SLA |
|---|---|---|---|---|
| `actions-security.yml` | PR-deterministic + post-merge | actions-security | each PR, merge queue, push, manual | — |
| `add-help-wanted.yml` | post-merge | Add Help Wanted | issues | — |
| `adoption-metrics.yml` | post-merge + scheduled | Adoption metrics snapshot | `0 9 1 * *`, manual | — |
| `arm64-boot-probe.yml` | PR-deterministic + post-merge + scheduled | arm64 boot probe | each PR, `23 4 * * 3`, manual | — |
| `asahi-hw-nightly-one.yml` | post-merge + scheduled | Asahi hardware smoke (one) | caller cadence | — |
| `asahi-hw-nightly.yml` | post-merge + scheduled | Asahi hardware smoke (Tier 2 rental) | `16 6 * * *`, manual | — |
| `attest-sbom.yml` | post-merge + scheduled | Attest SBOMs | `40 4 * * *`, workflow completion, manual | — |
| `aurora-trial-families.yml` | PR-deterministic + post-merge | Aurora trial (families) | each PR, manual | — |
| `aurora-trial.yml` | PR-deterministic + post-merge | Aurora trial | each PR, manual | — |
| `bootc-lifecycle.yml` | post-merge + scheduled | `lifecycle` | `10 5 * * 4`, manual | `lifecycle`: 8d |
| `build-albacore.yml` | post-merge + scheduled | Build Albacore | `20 2 * * *`, manual | — |
| `build-archlinuxarm-base.yml` | post-merge + scheduled | Build Arch Linux ARM base | push, `40 2 * * 1`, manual | — |
| `build-bonito-rawhide.yml` | post-merge + scheduled | Build Bonito-rawhide | `50 10 * * *`, manual | — |
| `build-bonito.yml` | post-merge + scheduled | Build Bonito | `20 3 * * *`, manual | — |
| `build-flavor.yml` | post-merge | Build Flavor | manual | — |
| `build-flounder-sid.yml` | post-merge + scheduled | Build Flounder-sid | `50 11 * * 4`, manual | — |
| `build-flounder.yml` | post-merge + scheduled | Build Flounder | `50 3 * * *`, manual | — |
| `build-grouper.yml` | post-merge + scheduled | Build Grouper | `20 10 * * *`, manual | — |
| `build-guppy.yml` | post-merge + scheduled | Build Guppy | `35 2 * * 2`, manual | — |
| `build-hummingbird.yml` | post-merge + scheduled | Build Hummingbird | `20 22 * * 5`, manual | — |
| `build-icefish.yml` | PR-deterministic + post-merge + scheduled | Build Icefish | each PR, push, `50 0 * * *`, manual, caller cadence | — |
| `build-marlin.yml` | post-merge + scheduled | Build Marlin | `50 2 * * *`, manual | — |
| `build-sailfin.yml` | post-merge + scheduled | Build Sailfin | `50 9 * * *`, manual | — |
| `build-skipjack.yml` | post-merge + scheduled | Build Skipjack | `20 11 * * *`, manual | — |
| `build-snapper.yml` | PR-deterministic + post-merge | Build Snapper | each PR, push, manual, caller cadence | — |
| `build-stingray.yml` | post-merge + scheduled | Build Stingray (experimental) | `50 1 * * 0`, manual | — |
| `build-toolchain.yml` | PR-deterministic + post-merge | build-toolchain | each PR, push, manual | — |
| `build-variant.yml` | PR-deterministic + post-merge + scheduled | Unified Build | caller cadence | — |
| `build-wahoo.yml` | post-merge + scheduled | Build Wahoo (experimental) | `20 1 * * 6`, manual | — |
| `build-wolffish.yml` | post-merge + scheduled | Build Wolffish (experimental) | `35 1 * * *`, manual | — |
| `build-yellowfin.yml` | post-merge + scheduled | Build Yellowfin | `20 9 * * *`, manual | — |
| `bump-base-images.yml` | post-merge + scheduled | Bump base images | `30 22 * * *`, manual | — |
| `catalog-facts.yml` | post-merge + scheduled | Catalog Facts | `12 6 * * *`, manual | — |
| `check-base-image-pins.yml` | post-merge + scheduled | `rebuildable`, `arch_honesty` | `10 22 * * *`, manual | `rebuildable`: 2d, `arch_honesty`: 2d |
| `check-download-checksums.yml` | PR-deterministic + post-merge + scheduled | Check download checksums | each PR, `35 22 * * *`, manual | — |
| `ci-reaper.yml` | post-merge + scheduled | CI reaper | `47 4 * * *`, manual | — |
| `config-reference-materialization.yml` | post-merge | Materialize customized reference | manual | — |
| `content-filter.yaml` | post-merge | Check for Spammy Issue Comments | issue_comment | — |
| `corral-boot-gate.yml` | PR-deterministic + post-merge | Corral Boot Gate | each PR, manual | — |
| `coverage-upload.yml` | PR-deterministic + post-merge | Coverage upload | caller cadence | — |
| `daily-verify.yml` | post-merge | Daily Image Verification | manual | — |
| `dead-gate-report.yml` | post-merge + scheduled | Dead gate report | `17 6 * * 1`, manual | — |
| `desktop-contract-sweep.yml` | post-merge + scheduled | `desktop`, `no_silent_omissions` | `0 8 * * *`, manual | `desktop`: 2d, `no_silent_omissions`: 2d |
| `desktop-switch-vm.yml` | PR-deterministic + post-merge + scheduled | Desktop switch VM test | each PR, `45 14 * * 1`, manual, caller cadence | — |
| `diagnostic-oci-rpm-consumer.yml` | post-merge | Diagnostic OCI RPM consumer | manual | — |
| `drop-bot-review-requests.yml` | PR-deterministic | Drop bot review requests | each PR | — |
| `fork-simulation.yml` | post-merge + scheduled | Fork PR simulation | `17 8 * * 1`, manual | — |
| `frontend-parity.yml` | post-merge + scheduled | frontend parity | `30 6 * * *`, manual | — |
| `gdm-paint-benchmark.yml` | post-merge | GDM Paint Benchmark | manual | — |
| `generate-changelog-release.yml` | post-merge + scheduled | Generate Release | `05 11 * * *`, manual | — |
| `ghcr-partial-pull-check.yml` | post-merge + scheduled | GHCR Partial-Pull Compatibility Canary | `30 8 * * 1`, manual | — |
| `gnome-setup-series.yml` | PR-deterministic | gnome-setup series | caller cadence | — |
| `graduation-check.yml` | post-merge + scheduled | Graduation Check | `25 7 * * 1`, manual | — |
| `guppy-pantheon-image-probe.yml` | PR-deterministic + post-merge | Guppy Pantheon image probe | each PR, manual | — |
| `guppy-pantheon-overlay-probe.yml` | PR-deterministic + post-merge | Guppy Pantheon overlay probe | each PR, manual | — |
| `hybrid-third-party.yml` | PR-deterministic + post-merge + scheduled | Hybrid medium third-party tools | each PR, `23 11 * * *`, manual | — |
| `image-installer.yml` | PR-deterministic + post-merge + scheduled | Image installer | each PR, push, `23 6 * * 1-6`, `23 6 * * 0`, manual, caller cadence | — |
| `installer-disk-scenarios.yml` | PR-deterministic + post-merge | Installer disk scenarios | each PR, manual | — |
| `installer-fisherman-pins.yml` | PR-deterministic + post-merge + scheduled | Installer fisherman pins | each PR, `0 5 * * *`, manual | — |
| `installer-rune-xfce.yml` | post-merge | Installer Rune XFCE | manual | — |
| `installer-screenshots.yml` | post-merge + scheduled | Installer Walkthrough Screenshots | `20 5 * * 1`, manual | — |
| `installer-smoke.yml` | post-merge | Installer Smoke | manual | — |
| `iso-e2e.yml` | PR-deterministic + post-merge + scheduled | `iso` | each PR, `26 6 * * 1`, manual | `iso`: 8d |
| `issue-intake-check.yml` | post-merge | Issue intake check | issues | — |
| `just-fix.yml` | PR-deterministic + post-merge | Just Fix | each PR, push | — |
| `lint.yml` | PR-deterministic | Lint and Check | merge queue, caller cadence | — |
| `live-initramfs.yml` | post-merge | Live Initramfs Artifacts | manual | — |
| `live-iso-bootc.yml` | PR-deterministic + post-merge | Live ISOs (Tacklebox) | each PR, manual | — |
| `live-overlay.yml` | post-merge + scheduled | Live Overlay Artifacts | push, `30 9 * * 3`, `57 */6 * * *`, manual | — |
| `luks-e2e.yml` | post-merge + scheduled | `install` | `0 7 1 * *`, `5 7 1 */3 *`, manual, caller cadence | `install`: 35d |
| `matrix-status.yml` | PR-deterministic + post-merge + scheduled | Matrix Status | each PR, `5 6 * * *`, workflow completion, manual | — |
| `measure-ci-cadence.yml` | post-merge | Measure CI cadence | manual | — |
| `merge-queue-builds.yml` | PR-deterministic | Merge queue builds | merge queue | — |
| `mesa-3969-compare.yml` | post-merge | Mesa 3969 signed build and controlled comparison | manual | — |
| `negativo17-outage-proof.yml` | post-merge + scheduled | negativo17 outage proof | `47 12 * * 0`, manual | — |
| `nvidia-sync.yml` | PR-deterministic + post-merge | NVIDIA Inheritance Sync | each PR, push, manual | — |
| `package-parity.yml` | post-merge + scheduled | `parity` | `40 8 * * *`, manual | `parity`: 2d |
| `pages.yml` | post-merge | GitHub Pages | push, repository dispatch, manual | — |
| `post-build-luks-e2e.yml` | post-merge + scheduled | Post-Build LUKS E2E | `36 6 * * 4`, workflow completion, manual | — |
| `pr-nudges.yml` | PR-deterministic | PR Reminders | each PR | — |
| `pr.yml` | PR-deterministic | PR | each PR | — |
| `promote-stable.yml` | post-merge + scheduled | Promote Stable | `0 6 * * *`, manual | — |
| `publish-proof.yml` | PR-deterministic + post-merge | Publish credential proof | each PR, manual | — |
| `qualify-config-only-images.yml` | post-merge | Qualify config-only images | manual | — |
| `qualify-hummingbird-oci.yml` | post-merge | Qualify Hummingbird OCI packages | manual | — |
| `qualify-image-packages.yml` | post-merge | Qualify image packages | manual | — |
| `r2-dependency-report.yml` | post-merge + scheduled | R2 dependency report | `41 6 * * 1`, manual | — |
| `randomized-tests.yml` | post-merge + scheduled | Randomized Tests | `30 3 * * *`, manual | — |
| `ratchet.yml` | PR-deterministic + post-merge | Ratchet | each PR, merge queue, push, manual | — |
| `removal-build-check.yml` | post-merge | Removal build check | manual | — |
| `renovate-checksum-pins.yml` | post-merge | Renovate checksum pins | push | — |
| `renovate-gated-automerge.yml` | post-merge | Renovate gated automerge | push, workflow completion | — |
| `renovate-health.yml` | PR-deterministic + post-merge + scheduled | Renovate health | each PR, `19 9 * * 1`, manual | — |
| `renovate-pr-age.yml` | post-merge + scheduled | Renovate PR age | `10 7 * * *`, manual | — |
| `rerun-infra-failures.yml` | post-merge | Re-run infra failures | workflow completion, manual | — |
| `rerun-startup-failures.yml` | post-merge + scheduled | Re-run startup failures | `13 */3 * * *`, manual | — |
| `reusable-build-artifacts.yml` | PR-deterministic + post-merge + scheduled | Artifacts | caller cadence | — |
| `reusable-build-image.yml` | PR-deterministic + post-merge + scheduled | `builds`, `desktop`, `boots`, `no_silent_omissions` | caller cadence | `builds`: 2d, `desktop`: 2d, `boots`: 2d, `no_silent_omissions`: 2d |
| `rpak-smoke.yml` | post-merge | rpak smoke | manual | — |
| `scheduled-failure-alert.yml` | post-merge | Scheduled failure alert | workflow completion | — |
| `scorecard.yml` | post-merge + scheduled | Scorecard supply-chain security | `38 0 * * 4`, branch_protection_rule | — |
| `sigpolicy-vm.yml` | PR-deterministic + post-merge | Signature policy VM test | each PR, manual | — |
| `snapshot-upstreams.yml` | post-merge + scheduled | Snapshot upstreams | `10 9 * * 1`, manual | — |
| `test.yml` | PR-deterministic + post-merge | `builds` | merge queue, push, manual, caller cadence | `builds`: 2d |
| `tuna-pr-images.yml` | PR-deterministic | Tuna PR images | each PR, caller cadence | — |
| `ucd-pantheon-probe.yml` | post-merge | UCD Pantheon probe | manual | — |
| `update-build-status.yml` | post-merge + scheduled | Update README build status | `30 13 * * *`, manual | — |
| `validate-renovate.yaml` | PR-deterministic + post-merge | Validate Renovate Config | each PR, push | — |
| `verify-asahi-one.yml` | PR-deterministic + post-merge + scheduled | Verify Asahi image (one) | caller cadence | — |
| `verify-asahi.yml` | post-merge + scheduled | Verify Asahi image | `40 5 * * *`, manual | — |
| `verify-release-signatures.yml` | post-merge | Verify release-key signatures | manual | — |
| `verify-sibling-signatures.yml` | post-merge + scheduled | Verify sibling signatures | `17 7 * * *`, manual | — |
| `weekly-boot-report.yml` | post-merge + scheduled | Weekly Boot Screenshot Report | `0 10 * * 1`, manual | — |
| `weekly-desktop-screenshots.yml` | post-merge + scheduled | Weekly Desktop Screenshots | `0 2 * * 1`, manual | — |
| `weekly-qcow2-screenshots.yml` | post-merge + scheduled | Weekly QCOW2 Boot Screenshots | `0 20 * * 0`, manual | — |

<!-- END GENERATED CI LANES -->

## Merge queue and gates

`main` takes changes only through the merge queue. Three checks must pass:
`Lint`, `Unit Tests` and `gnome-setup series builds`.
[`BRANCH-PROTECTION.md`](BRANCH-PROTECTION.md) has the ruleset as read on
2026-11-29. Queue a pull request with `gh pr merge N --auto --merge`.

Four kinds of gate stand between a change and a published image:

- **The boot gate.** Corral installs the candidate image to a disk and boots it
  under QEMU. The Gate job of `reusable-build-image.yml` runs it before
  Promote. See [Boot gates](PIPELINE.md#boot-gates). Corral has no virgl
  display, so the Gate does not schedule COSMIC, niri or `xfwl4` cells.
- **The desktop contract.** The image prints markers on the serial console, and
  the gate fails on a `FAIL` marker.
- **The installer e2e.** `image-installer.yml` builds the hybrid medium. It
  then runs the seven-stage install from a USB image and from a CD image. It
  runs the promoted cells Monday to Saturday and all grid cells on Sunday. A
  pull request with the label `run-installer-e2e` runs one
  cell, and a dispatch runs any cell. [IMAGE-INSTALLER.md](IMAGE-INSTALLER.md)
  describes it, including the hosted GPU path.
- **The sibling gates.** Brussels and Tromsø publish `latest` without a boot
  gate (#5087).

[WHAT-WE-CAN-PROVE.md](WHAT-WE-CAN-PROVE.md) says which cells have passed the
installer e2e, with run ids.

## Overview
This specification defines the target design for the matrix-driven CI/CD pipeline
for TunaOS, consolidating redundant workflows and optimizing the build process.

## Central Configuration (`tunaos.toml`)

`tunaos.toml` owns the matrix. CI creates the ignored
`.github/build-config.yml` adapter before legacy `yq` readers run.
Edit TOML and run `python3 scripts/config.py validate` to check the result.
The [migration plan](PRIMARY-CONFIG-MIGRATION.md) lists the later package and
brand steps; the matrix move does not complete those steps.

This excerpt shows the flavor shape inside the existing full config:

```toml
[[variants.yellowfin.flavors]]
id = "gnome"
stage = 2
build_image = true
build_iso = true
build_qcow2 = true
```

## Workflow Architecture (`.github/workflows/build-variant.yml`)

### Jobs:
1. **`generate_matrix`**:
    - Reads `.github/build-config.yml`.
    - Merges with manual inputs (for `workflow_dispatch`).
    - Outputs a JSON matrix for subsequent jobs.
2. **`build_base`, `build_stage2`, `build_stage3`, `build_stage4`**:
    - Use the generated per-stage matrices.
    - Run on specialized runners (Ubuntu for amd64, ARM runners for arm64).
3. **`build_artifacts_s{2,3,4}` (ISO/QCOW2 per stage)**:
    - Per-stage artifact jobs: `build_artifacts_s2` (needs stage 2), `build_artifacts_s3` (needs stage 3), `build_artifacts_s4` (needs stage 4).
    - Stage-4 failures do not block stage-2/3 ISOs.
    - Uses per-stage artifact matrices to determine which formats to generate.
    - Signs each ISO and keeps it only as a one-day workflow artifact. No ISO
      goes to R2 or to GitHub Releases ([r2-exit.md](r2-exit.md)).

## Composite Actions
- **`.github/actions/setup-tunaos`**, **`prepare-config`**, **`setup-yq`** and **`ghcr-login`** prepare the runner.

## Benefits
- **Maintainability**: Edit the primary TOML to add a variant or flavor.
- **Efficiency**: Parallel matrix builds reduce total CI time.
- **Consistency**: All flavors use the same underlying build and publish logic.
