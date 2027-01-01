# Shared contract inventory

This page lists the contracts that a fork and its frontends share with
TunaOS ([#3475](https://github.com/tuna-os/tunaOS/issues/3475)). It names the
owner of each boundary and what that boundary does not cover yet. The
[fork delivery procedure](FORK-DELIVERY.md) lists the fixture families and the
frontend declarations.

A pass on any fixture here is not build, boot or install evidence.

Fixture paths are below `tests/fixtures/`.

| Boundary | Schema or validator (owner) | Version | Consumers | Fixtures | Compatibility policy | Known gaps |
|---|---|---|---|---|---|---|
| Fork branding | `scripts/lib/tunaos_config.py`; source is `tunaos.toml` | `schema_version` 1 for the whole file | `scripts/config.py`, `scripts/branding/make-logos.py`, `scripts/branding/make-lettermarks.py`, `scripts/generate-countme-allowlist.py`, `scripts/install-checkpoints.py`. Images read the generated `build_scripts/lib/identity.env` and `build_scripts/lib/variant-identity.tsv`, for example in `build_scripts/90-image-info.sh` | `fork-config-v1/` | Unknown keys and other versions are rejected. A change of meaning needs a new version and corpus directory | The corpus covers `[project]`, `[defaults.branding]`, `codename` and `branding`, not the whole file. It does not show that an image displays the brand ([#4105](https://github.com/tuna-os/tunaOS/issues/4105)) |
| Package plan and transaction receipts | `scripts/lib/portable_add.py`; the installed receipt comes from `build_scripts/lib/image-packages.sh` | Plan `schema_version` 1 | `scripts/config-packages.py`; `scripts/qualify-image-packages.py` reads the installed `image-packages.tsv` receipt | `portable-add-plan-v1/` for plans; `installed-package-receipt-v1/` for the installed receipt | Plans: unknown fields and other versions are rejected. A change of meaning needs a new version and corpus directory. The installed receipt has no version field; a change of meaning needs a new corpus directory | The image labels that bind a plan to a target are not authenticated. The installed receipt corpus covers only the single-required-package receipt that the qualifier reads, not every receipt the producer can write. The qualifier accepts other line endings than the producer writes |
| Package catalogs | `scripts/lib/package_catalogs.py`; signed APT metadata in `scripts/lib/signed_apt.py`; index receipts in `scripts/lib/package_authoring.py` | Catalog 2, target observation 2, base observation 1, index receipt 1 | `scripts/lib/tunaos_config.py`, `scripts/lib/portable_add.py`, `scripts/search-base-packages.py`, `scripts/observe-package-base.py`, `scripts/refresh-package-observation.py` | `package-catalog-v2/` for the catalog table; `package-index-receipt-v1/` for index receipts; `package-base-observation-v1/` for base observations; `package-target-observation-v2/` for target observations; `package-catalog/`, `primary-packages/`; tests `tests/test_package_catalogs.py`, `tests/test_package_catalog_grouper.py` and `tests/test_signed_apt.py` | Other versions are rejected. A reviewed refresh writes a version 1 target observation again as version 2 | The target observation corpus checks reviewed pins against a synthetic checkout only: it does not build an image or authenticate the observation ([known gaps](../tests/fixtures/package-target-observation-v2/README.md)). The base observation corpus checks reviewed pins only: it does not pull an image, authenticate the observation or check repository signatures ([known gaps](../tests/fixtures/package-base-observation-v1/README.md)). The index receipt corpus covers the receipt binding only, not repository signatures or an install transaction ([known gaps](../tests/fixtures/package-index-receipt-v1/README.md)). The catalog corpus covers the table only, not signed metadata, observation binding or freshness against the clock ([known gaps](../tests/fixtures/package-catalog-v2/README.md)). Signed metadata acquisition is for APT only |
| Image identity and destination | `[build.publish]` in `tunaos.toml` (`scripts/lib/tunaos_config.py`); resolver `scripts/publish-destination.sh`; shared types in `schemas/identity.schema.json` | `tunaos.toml` 1. `identity.schema.json` has no version of its own | `scripts/published-image-ref.sh`, `scripts/build-image-inner.sh`, `scripts/lib/publish_destination.py`, `build_scripts/90-image-info.sh`; `schemas/build-health.schema.json` uses the shared types | `publish-destination-v1/`; tests `tests/test_publish_destination.py` and `tests/test_derived_publish_refs.py`. Digest and platform mismatch cases are in `portable-add-plan-v1/` | `[build.publish]` is optional. The order of precedence is in `scripts/lib/publish-destination.sh` | The values of `IMAGE_REGISTRY`, `REPO_ORGANIZATION` and `GITHUB_REPOSITORY_OWNER` are not validated. The corpus does not cover `identity.schema.json` or published image refs |
| Installer evidence reuse | `scripts/qualification-evidence.py verify-reuse`; `schemas/qualification-reuse-v1.schema.json` | `schemaVersion` 1 | No production caller in this repository; the conformance test only | `qualification-evidence-v1/` | Unknown fields and other versions are rejected. A change of meaning needs a new version and corpus directory | A consistent receipt does not authenticate its producer |
| Qualification report | `scripts/qualification-evidence.py report`; `schemas/qualification-report-v1.schema.json` | `schemaVersion` 1 | No production caller in this repository; the conformance test only | `qualification-report-v1/` | As above. The schema is a closed public allowlist | No published image has a report from this journey. Reporting is owned by [#3381](https://github.com/tuna-os/tunaOS/issues/3381) |
| Screen checkpoints | `scripts/install-checkpoints.py`; contract `tests/install-pipeline-screens.yaml` | `schema_version` 1 | `scripts/iso-e2e.sh`, which `.github/workflows/luks-e2e.yml` runs | `install-checkpoints-v1/` | Unknown keys and other versions are rejected. Optional keys can be added without a new version, because an older reader refuses them. The summary only gains fields | See below |
| ISO media provenance | `scripts/iso_media_provenance.py`; `schemas/iso-media-provenance-v2.schema.json`; [ADR 0014](adr/0014-iso-media-provenance-contract.md) | Version 2 | `scripts/iso_media_receipt_handoff.py`, `scripts/iso_artifact_transport.py`, `scripts/iso_authoritative_transport.py`, `scripts/iso_canonical_collection.py`; no production qualification policy reads them | `iso-media-provenance-v2/`, `iso-artifact-transport-v1/` | Legacy evidence is diagnostic only ([RFC 014](rfc/rfc014-iso-media-provenance.md)) | Content identity does not authenticate a producer. No matching-media install proof |

## Screen checkpoint gaps

The [checkpoint page](INSTALL-PIPELINE-CHECKPOINTS.md) describes the contract.
These limits apply:

- Only the visual journey writes a qualifying receipt. A normal checkpoint run
  records a [`binding`](INSTALL-PIPELINE-CHECKPOINTS.md#receipt-binding) of what
  it can know, marks boot, session and cleanup `not-run`, and never qualifies a
  published image.
- `evidence_class`, `image_digest` and the digests in `binding` are what the
  caller declares or the harness computes. Nothing authenticates them.
  `scripts/iso-e2e.sh` passes no `--image-digest`, so it cannot declare
  `published-image` or `installed-media`.
- The fixtures use synthetic transcripts and composed frames. A fixture pass is
  not build, boot or install evidence, and no published image is qualified by
  one.

## Accepted limits and owners

These are decided limits of [#3475](https://github.com/tuna-os/tunaOS/issues/3475):

- **Pixels are not redacted.** Screenshots, kept copies, crops, contact sheets
  and timelapses rely on the secret-entry capture guard of the visual journey,
  masked password fields and test-only credentials.
- **Text redaction is by known value.** The harness passwords and private key
  blocks are removed from the checkpoint output and the uploaded text logs
  ([details](INSTALL-PIPELINE-CHECKPOINTS.md#redaction-and-the-upload-allowlist)).
  Not covered: a misread or differently spaced secret, other files written by
  other scripts, and the uploads of other workflows.
- **One adapter.** Only `InstalledJourney` implements the interface below. A
  second adapter is needed only before a shared library is extracted, and none
  is being extracted.
- **Frontends.** Each installer frontend declares its shared contract version
  and backend operations in tuna-os/installer
  ([tuna-os/installer#684](https://github.com/tuna-os/installer/issues/684)).
  [Fork delivery](FORK-DELIVERY.md), step 4, records what those declarations
  cover.

Other issues own the published-image and runtime acceptance:

- region and OCR calibration:
  [#4102](https://github.com/tuna-os/tunaOS/issues/4102)
- About, greeter, splash and first-session wallpaper:
  [#4103](https://github.com/tuna-os/tunaOS/issues/4103)
- Rawhide Plymouth: [#4104](https://github.com/tuna-os/tunaOS/issues/4104)
- branding wiring: [#4105](https://github.com/tuna-os/tunaOS/issues/4105)
- encrypted pre-secret prompt:
  [#4090](https://github.com/tuna-os/tunaOS/issues/4090)
- reporting: [#3381](https://github.com/tuna-os/tunaOS/issues/3381)

## Checkpoint adapter interface

`InstalledJourney` in `scripts/install-checkpoints.py` is the one adapter here
with this interface:

| Method | Does |
|---|---|
| `capture` | takes bounded fresh frames until the expected screen is painted |
| `observe_state` | reads state from the guest |
| `perform_action` | changes state in the guest |
| `await_predicate` | waits for a condition, inside the journey deadline |
| `collect_evidence` | writes the receipt and merges it into the summary |

QMP, X11, accessibility, Broadway, macOS and PTY mechanisms stay local to
their adapters. No shared library is extracted. Two real adapters must first
pass the same versioned fixtures.

## Catalog: #3431 and RFC 013

The only distro catalog is `tunaos.toml`, `schema_version` 1. Its validator is
`scripts/lib/tunaos_config.py`. This repository does not add a second catalog
from [#3431](https://github.com/tuna-os/tunaOS/pull/3431).
[RFC 013](rfc/rfc013-single-fork-config.md) asks for one catalog schema, which
agrees with this. The package catalogs above are index metadata, not a distro
catalog.
