# Verify TunaOS artifacts

TunaOS uses Sigstore Cosign to sign its OCI images with a keyless identity from
GitHub Actions. You need no key or password to verify that signature.
Verification checks both the artifact digest and the identity of the protected
workflow that built it. Some images also carry a release-key signature; see
[SECURITY.md](../SECURITY.md#security-model).

## Install Cosign

Use Cosign 3.0.6 or newer. Follow the upstream installation instructions and
verify the Cosign binary before using it.

## Verify an OCI image

Always resolve and verify an immutable digest, even when you start from a
friendly tag:

```bash
image=ghcr.io/tuna-os/yellowfin:gnome
digest=$(skopeo inspect "docker://${image}" | jq -r .Digest)
ref="ghcr.io/tuna-os/yellowfin@${digest}"

cosign verify "${ref}" \
  --certificate-identity \
    "https://github.com/tuna-os/tunaOS/.github/workflows/reusable-build-image.yml@refs/heads/main" \
  --certificate-oidc-issuer \
    "https://token.actions.githubusercontent.com"
```

The command must exit successfully. Do not replace the identity or issuer with
an unrestricted regular expression.

## Verify the SPDX SBOM attestation

Each published platform image has a signed attestation in SPDX JSON format. A
**different workflow** signs it: `attest-sbom.yml` runs after the build run
finishes. So an outage of Sigstore gives that run its own result, not the
result of the nightly ([#2282](https://github.com/tuna-os/tunaOS/issues/2282)).
The identity below shows this. The identity of the image signature, above,
stays the same.

```bash
cosign verify-attestation "${ref}" \
  --type spdxjson \
  --certificate-identity \
    "https://github.com/tuna-os/tunaOS/.github/workflows/attest-sbom.yml@refs/heads/main" \
  --certificate-oidc-issuer \
    "https://token.actions.githubusercontent.com"
```

Cosign prints the verified in-toto statement. Its `subject[].digest.sha256`
must match the digest in `ref`. The predicate contains the SPDX document for
that platform image. The document lists the packages and the relationships
between them. It does not list the files of each package. With the files, the
document was 38-123 MB, and Rekor refuses a request over 24 MiB
([#2697](https://github.com/tuna-os/tunaOS/issues/2697)).

## Trust boundary

The accepted identity is intentionally narrow:

- repository: `tuna-os/tunaOS`;
- workflow: `.github/workflows/reusable-build-image.yml` for image signatures,
  `.github/workflows/attest-sbom.yml` for SBOM attestations;
- ref: protected `refs/heads/main`;
- OIDC issuer: GitHub Actions.

A signature from a fork, pull-request ref, another repository, another
workflow, or another identity provider does not satisfy this policy.

## Devices do not check the release-key signature yet

The release-key signature (`icefish/keys/tuna-os.pub`) is added when a publish
from the default branch promotes a variant image. An installed system does not
check it today: its container policy has no scope for it, so
`bootc switch --enforce-container-sigpolicy` does not refuse an unsigned
`ghcr.io/tuna-os` image. The keyless signature above is checked by you, and at
promotion.

When device enforcement is turned on, it will refuse tags without the
release-key signature, including older tags, and `-candidate` tags. No date is
set. The workflow `verify-release-signatures.yml` (run by hand) reports which
published tags carry the signature today.

## ISO files

TunaOS publishes no ISO, so there is no ISO checksum or signature to verify.
You make the installer yourself, with
[Escape Hatch](https://github.com/tuna-os/escape-hatch#download) or
[in your browser](https://iso.tunaos.org). Both start from signed images on
GHCR. To check the source of an ISO that you built, verify the image that you
chose, as shown above.
