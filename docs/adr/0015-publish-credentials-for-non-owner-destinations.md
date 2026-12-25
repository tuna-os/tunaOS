# ADR 0015: Credentials for non-owner publish destinations

- Status: accepted
- Date: 2026-10-25
- Approval: maintainer decisions on every numbered decision of RFC 016, given on 2026-10-25 through the orchestrator the maintainer delegated to. They are in the RFC's [Decisions](../rfc/rfc016-publish-credentials.md#decisions) table.
- RFC: [RFC 016](../rfc/rfc016-publish-credentials.md)
- Issue: [#3801](https://github.com/tuna-os/tunaOS/issues/3801)
- Implementation: [#3853](https://github.com/tuna-os/tunaOS/pull/3853)

## Context

`[build.publish]` can name a destination outside `ghcr.io/<owner>`. Every
publish job logs in to `ghcr.io` with `GITHUB_TOKEN`, which can write only the
owner's packages, so such a destination fails at its first push.

## Decision

- A destination of `ghcr.io/<owner>` keeps the existing steps unchanged.
- Any other destination needs two secrets: `TUNAOS_PUBLISH_USERNAME` and
  `TUNAOS_PUBLISH_PASSWORD`. They are in a `publish` environment that only
  `main` can deploy.
- It also needs the variable `TUNAOS_PUBLISH_SCOPE`, equal to the destination.
  One scope for each repository. The match is exact.
- Only `push`, `schedule` and `workflow_dispatch` runs publish.
- Login follows **Build Image**, so the layer cache is read-only and no build
  step has the credential.
- Published destinations allow anonymous pull; pull-only jobs get no credential.
- CI never falls back to `ghcr.io/<owner>`. A missing, partial or mismatched
  input fails with a named code.
- For `ghcr.io/<other-org>`, docker and cosign keep one entry for all of
  `ghcr.io`. The maintainer accepts that limit.

## Consequences

- The stock repository sets no scope, so its jobs have no environment and no
  new step runs.
- A fork needs three settings and a robot token for one namespace.
- A fork with two destinations needs a later extension.
- Source tests use command stubs. `publish-proof.yml` [run 51828230986](https://github.com/tuna-os/tunaOS/actions/runs/51828230986)
  on `main` (2026-12-25, source `ccfdfe4ae25d2cbb14f41f7723f6fb37cab356f9`)
  proved login, push, pull by digest, key-pair sign and verify against a
  throwaway registry inside the CI job: scope `localhost:5000/publish-proof`,
  image `localhost:5000/publish-proof/tiny`, digest
  `sha256:ec0745973413c309faadc2fdae4ef123f78565f5def4e6f813be28dac0df6cd8`,
  the pinned registry image and cosign v3.1.6.
- Ruling of 2026-12-25, made on the maintainer's behalf: that run is the
  isolated test-registry proof #3801 asked for. No hosted namespace or token is
  needed to close the issue.
- Not run: a hosted non-owner registry with the `publish` environment secrets;
  anonymous pull; a full build pipeline run with `registry-secret`; GitHub
  resolving environment secrets in a reusable workflow; GitHub treating an
  empty `environment` as none; live verification of the main-only environment
  boundary during a publish. Prove these the first time a real non-owner
  destination is configured, before that destination is relied on.
- Note (2026-12-25): `ghcr.io/tuna-os/publish-proof` is on the owner path, so it
  cannot prove this decision. Do not mint a token or set a scope for it.
