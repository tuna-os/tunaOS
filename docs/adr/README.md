# Architecture Decision Records (ADRs)

This directory contains the Architecture Decision Records for tunaOS. These records are durable.

In ADRs, we document significant architectural and process decisions that the project made throughout its evolution. Each ADR captures context, rationale, trade-offs, and consequences.

## Lifecycle & Governance

[RFC-PROCESS.md](../RFC-PROCESS.md) governs the ADR process ([ADR 0004](0004-rfc-lifecycle.md) established it; the tracker issues are [#1093](https://github.com/tuna-os/tunaOS/issues/1093) / [#1094](https://github.com/tuna-os/tunaOS/issues/1094)).

When the project adopts an architectural change, significant refactor, or policy:
1. We draft and review an RFC per [RFC-PROCESS.md](../RFC-PROCESS.md).
2. Upon maintainer sign-off and merge, we record an ADR in `docs/adr/` with the format `NNNN-short-title.md`.
3. We backfill historical decisions as needed to ensure decision transparency.

## ADR Index

| ADR | Title | Status | Date | Tracking / Context |
|---|---|---|---|---|
| [0001](0001-gdx-to-nvidia-rename.md) | Rename GDX flavor to NVIDIA | Accepted | 2026-06 | Suffix clarity (`-gdx` → `-nvidia`) |
| [0002](0002-browser-iso-builder.md) | In-browser ISO builder with zero-publish architecture | Accepted | 2026-08 | [#667](https://github.com/tuna-os/tunaOS/issues/667), [#1203](https://github.com/tuna-os/tunaOS/issues/1203) |
| [0003](0003-mkosi-co-build-poc.md) | mkosi unified image co-build investigation and PoC | Recorded | 2026-08-11 | [#999](https://github.com/tuna-os/tunaOS/issues/999) |
| [0004](0004-rfc-lifecycle.md) | RFC lifecycle policy (RFC-PROCESS.md) | Accepted | 2026-08-11 | [#1093](https://github.com/tuna-os/tunaOS/issues/1093), [#1094](https://github.com/tuna-os/tunaOS/issues/1094) |
| [0005](0005-flavor-equality.md) | Flavor equality, no primary desktop tier | Accepted | 2026-08-11 | [#1315](https://github.com/tuna-os/tunaOS/issues/1315), [#1316](https://github.com/tuna-os/tunaOS/issues/1316) |
| [0006](0006-date-based-versioning.md) | Date-based versioning + stability tiers | Accepted; tiers superseded by [0016](0016-testing-and-stable-image-rings.md) | 2026-08-13 | [VERSIONING.md](../VERSIONING.md), [#274](https://github.com/tuna-os/tunaOS/issues/274) |
| [0007](0007-registry-mirror-support.md) | Registry mirror support & fallback architecture | Accepted | 2026-08-13 | RFC-009, `registry-map.yaml` |
| [0008](0008-shell-python-boundary.md) | Where shell ends and Python begins | Accepted | 2026-08-14 | [#1651](https://github.com/tuna-os/tunaOS/issues/1651) |
| [0009](0009-suite-common-namespace-ownership.md) | Clarify suite-common namespace ownership | Accepted | 2026-08-19 | [#1585](https://github.com/tuna-os/tunaOS/pull/1585) |
| [0010](0010-spec-driven-work-with-spektacular.md) | Spec-driven work with Spektacular | Accepted | 2026-09-24 | [RFC 011](../rfc/rfc011-spektacular.md), [#2673](https://github.com/tuna-os/tunaOS/issues/2673) |
| [0011](0011-private-adoption-metrics.md) | Private adoption metrics | Accepted | 2026-09-27 | [RFC 012](../rfc/rfc012-private-adoption-metrics.md), [#2775](https://github.com/tuna-os/tunaOS/issues/2775) |
| [0012](0012-fork-config-compatibility-foundation.md) | Fork config compatibility foundation | Superseded by #3668/#3807 | 2026-10-18 | [RFC 013](../rfc/rfc013-single-fork-config.md), [#3433](https://github.com/tuna-os/tunaOS/issues/3433) |
| [0013](0013-fork-config-consumer-preview.md) | Opt-in fork config consumer preview | Superseded; retired by #3807 | 2026-10-19 | [RFC 013](../rfc/rfc013-single-fork-config.md), [#3439](https://github.com/tuna-os/tunaOS/pull/3439) |
| [0014](0014-iso-media-provenance-contract.md) | Versioned ISO media provenance | Accepted approach, contract stage | 2026-10-19 | [RFC 014](../rfc/rfc014-iso-media-provenance.md), [#3381](https://github.com/tuna-os/tunaOS/issues/3381) |
| [0015](0015-publish-credentials-for-non-owner-destinations.md) | Credentials for non-owner publish destinations | Accepted | 2026-10-25 | [RFC 016](../rfc/rfc016-publish-credentials.md), [#3801](https://github.com/tuna-os/tunaOS/issues/3801) |
| [0016](0016-testing-and-stable-image-rings.md) | `:testing` and `:stable` image rings, no LTS | Accepted | 2026-10-30 | [RFC 018](../rfc/rfc018-testing-stable-rings.md), [#4154](https://github.com/tuna-os/tunaOS/issues/4154) |
| [0017](0017-protected-package-removal.md) | Protected native-package removal | Accepted (design); implementation not started | 2026-10-31 | [RFC 017](../rfc/rfc017-protected-package-removal.md), [#3803](https://github.com/tuna-os/tunaOS/issues/3803) |
| [0018](0018-image-installer-suite-and-fisherman-retirement.md) | Image-based installer suite; retirement of fisherman and bootc-installer | Accepted; amended 2026-12-17: the medium is the default | 2026-11-22 | [#4905](https://github.com/tuna-os/tunaOS/issues/4905) |
| [0019](0019-packages-from-ghcr.md) | Image builds read the tunaOS package repositories from GHCR | Accepted | 2026-12-20 | [r2-exit.md](../r2-exit.md), [tunaos-packages R2-GHCR-MIGRATION.md](https://github.com/tuna-os/tunaos-packages/blob/main/docs/R2-GHCR-MIGRATION.md) |
| [0020](0020-apple-silicon-kernel-and-mesa-stack.md) | Apple Silicon kernel and Mesa stack: replace Asahi with Aurora Silicon | Accepted | 2026-12-24 | [#6090](https://github.com/tuna-os/tunaos/issues/6090) |
| [0021](0021-dispat-evaluation.md) | Do not adopt dispat for CI time savings | Accepted (rejected) | 2027-01-01 | [#6379](https://github.com/tuna-os/tunaOS/issues/6379) |
| [0022](0022-publish-the-no-restart-install.md) | Publish the install without a restart one image at a time | Accepted | 2027-01-01 | [#6498](https://github.com/tuna-os/tunaOS/issues/6498) |
| [0023](0023-dnf-package-catalog-trust.md) | Trust for dnf package catalogs | Accepted | 2027-01-01 | [#6676](https://github.com/tuna-os/tunaos/issues/6676) |
