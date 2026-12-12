# Security Policy

## Supported Versions

TunaOS images are built daily with weekly ISO publications. Images are
published with per-flavor tags (e.g. `gnome`, `kde`, `gnome-hwe`).
Only the most recent build of each flavor is actively supported.
See [VERSIONING.md](docs/VERSIONING.md) for the full tagging scheme.

| Variant | Base OS | Status |
|---|---|---|
| Yellowfin | AlmaLinux Kitten 10 | ✅ Mature |
| Albacore | AlmaLinux 10 | ✅ Mature |
| Skipjack | CentOS Stream 10 | ⚠️ Beta |
| Bonito | Fedora 44 | ⚠️ Beta |
| Bonito Rawhide | Fedora Rawhide | ⚠️ Beta |
| Sailfin | openSUSE Tumbleweed (rolling) | ⚠️ Beta |
| Guppy | Gentoo Linux (source-based) | ⚠️ Beta |
| Grouper | Ubuntu 26.04 | ⚠️ Beta |
| Marlin | Arch Linux (rolling) | ⚠️ Beta |
| Flounder | Debian 13 Trixie | ⚠️ Beta |
| Flounder Sid | Debian Sid (unstable, rolling) | ⚠️ Beta |
| Hummingbird | Fedora Hummingbird (hardened rolling Rawhide) | 🧪 Experimental |
| Gurnard | Ubuntu 24.04 Noble | 🧪 Experimental |
| Wahoo | Fedora ELN (EL11 preview, rolling) | 🧪 Experimental, dispatch-only |
| Redfin | Red Hat Enterprise Linux 10 | 🔒 Local-build only |

`Mature` means general availability. `Beta` means the image is available for
tests. [VARIANT-LIFECYCLE.md](VARIANT-LIFECYCLE.md) defines both terms.
`Experimental` is the label that [ROADMAP.md](ROADMAP.md), the canonical status
table, gives to variants that are not yet Beta. Experimental variants and
variants on a moving base have best-effort availability. We do not publish
Redfin because you must build it locally.

## Reporting a Vulnerability

**Please do not report security vulnerabilities through public GitHub issues.**

Instead, report them privately via GitHub Security Advisories:

1. Go to the [Security tab](https://github.com/tuna-os/tunaOS/security)
2. Click **Report a vulnerability**
3. Provide a detailed description of the issue, including steps to reproduce

You can expect:
- **Acknowledgment** within 48 hours
- **Status update** within 5 business days
- **Resolution timeline** based on severity

## Security Model

TunaOS images are:
- Built in CI from pinned base images (see `image-versions.yaml`)
- Signed keylessly with [Sigstore Cosign](https://github.com/sigstore/cosign)
  using the protected TunaOS GitHub Actions workflow identity
- Scanned for vulnerabilities via GitHub's built-in scanning
- Published with signed SPDX SBOM attestations

Fulcio issues a short-lived certificate for the GitHub Actions OIDC identity,
and the signature is recorded in Sigstore's transparency infrastructure. See
[`docs/VERIFY-ARTIFACTS.md`](docs/VERIFY-ARTIFACTS.md) for verification commands.
CI checks this signature before promotion.

### What an installed system checks on update

An installed system checks a signature only where its
`/etc/containers/policy.json` has a scope for the image. It cannot check the
keyless signature: containers/image matches a Fulcio certificate by email only,
and the GitHub Actions certificate has no email
([#4695](https://github.com/tuna-os/tunaOS/issues/4695)). So TunaOS is adding
a project signing key, in stages:

1. **Now.** The shipped images have no `ghcr.io/tuna-os` scope. The common
   policy's catch-all accepts every TunaOS image on `bootc upgrade` and
   `bootc switch --enforce-container-sigpolicy`, signed or not. Registry TLS and
   GHCR's access control are the only protection of the update path.
2. **When the owner creates the key.** CI signs every image with the key as
   well (`COSIGN_PRIVATE_KEY`), in the format containers/image reads, and
   Rekor records each signature. Installed systems still do not check it.
3. **After a VM test.** `build_scripts/bootc/cosign-image-policy.env` is set
   to 1. Images then ship the public key and require it for their own
   namespace, and an installed system refuses an update the key did not sign.

The steps, the VM test and key backup and rotation are in
[`runbooks/enable-image-signature-enforcement.md`](runbooks/enable-image-signature-enforcement.md).
From stage 2, TunaOS has a long-lived signing key. Its private half must have
an offline backup: once installed systems require it, a lost key stops their
updates.

Snapper (`ghcr.io/tuna-os/snapper`) and Icefish (`ghcr.io/tuna-os/icefish`)
are built by their own workflows. They are signed keylessly only, and their
policies have no scope for their own images. The stages above do not cover
them yet.

## Supply Chain Security

- Base images pinned by digest in `image-versions.yaml`
- Third-party GitHub Actions pinned to commit SHAs
- Release promotion needs successful keyless signature and SBOM-attestation
  verification against the expected repository workflow and protected ref
- Build secrets use BuildKit secret mounts, never environment variables
- Workflow credentials must not be embedded in URLs; use header-based Git
  authentication (for example, `http.extraheader`) when a private checkout
  is required
- RPM packages from official AlmaLinux/CentOS/Fedora repositories and verified COPRs

## Disclosure Policy

We follow coordinated disclosure:
1. Reporter submits vulnerability privately
2. We investigate and develop a fix
3. Fix is deployed to new builds
4. Advisory is published after deployment

See [`docs/AGENT_GUIDE.md`](docs/AGENT_GUIDE.md) for full build architecture details.
