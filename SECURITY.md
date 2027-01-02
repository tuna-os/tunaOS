# Security Policy

## Supported Versions

TunaOS images are built daily with weekly ISO publications. Images are
published with per-flavor tags (e.g. `gnome`, `kde`, `gnome-hwe`).
Only the most recent build of each flavor is actively supported.
See [VERSIONING.md](docs/VERSIONING.md) for the full tagging scheme.

| Variant | Base OS | Status |
|---|---|---|
| Yellowfin | AlmaLinux Kitten 10 | ⚠️ Beta |
| Albacore | AlmaLinux 10 | ⚠️ Beta |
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
| Wahoo | Fedora ELN (EL11 preview, rolling) | 🧪 Experimental |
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

TunaOS also has one long-lived release key, because the container policy on a
device cannot match the keyless identity. The private half is the
`COSIGN_PRIVATE_KEY` Actions secret; the public half is
[`icefish/keys/tuna-os.pub`](icefish/keys/tuna-os.pub).

| Image | Release-key signature | Checked on the device |
|---|---|---|
| Icefish | Yes | Yes |
| Variant images | Yes, when a publish from the default branch promotes the image | No ([#4695](https://github.com/tuna-os/tunaOS/issues/4695)) |
| Snapper | No | No |

An installed variant system still accepts an unsigned `ghcr.io/tuna-os` image,
also with `--enforce-container-sigpolicy`.

A device policy for variant images exists
([`build_scripts/bootc/sigpolicy.sh`](build_scripts/bootc/sigpolicy.sh)), but it
is **off by default** and no publish turns it on. A local build can, with
`TUNAOS_ENFORCE_SIGPOLICY=1`, to test it. It requires the release-key signature
for each variant image repository, not for all of `ghcr.io/tuna-os`. Before a
publish turns it on:

1. Promotion must not move a tag before the key signature exists. Promote now
   copies the image to a `<flavor>-signing` staging tag, signs and verifies
   that digest, and only then copies the same digest to the consumer tags. If
   signing fails, no consumer tag moves. **Not met.** Anonymous checks on
   2027-01-01 found no release-key signature on `yellowfin:gnome`,
   `yellowfin:gnome-testing`, `albacore:gnome`, `bonito:gnome` or
   `marlin:gnome`. The read-only
   [`verify-release-signatures.yml`](.github/workflows/verify-release-signatures.yml)
   workflow (manual) runs
   [`.github/scripts/verify-release-signatures.py`](.github/scripts/verify-release-signatures.py):
   it checks every published consumer tag, its index digest and its platform
   manifests, against `icefish/keys/tuna-os.pub` and fails unless all are
   signed. This condition is met when that run passes.
2. A VM test must show that `bootc upgrade` and
   `bootc switch --enforce-container-sigpolicy` accept a signed image and reject
   an unsigned one. The test exists:
   [`sigpolicy-vm.yml`](.github/workflows/sigpolicy-vm.yml) runs
   [`scripts/sigpolicy-vm-test.py`](scripts/sigpolicy-vm-test.py), with a
   throwaway key and a registry on the runner. **Met.** Run
   [53155652474](https://github.com/tuna-os/tunaos/actions/runs/53155652474)
   (`Signature policy VM test`, success on PR #6713 head 8893abed5,
   2027-01-01). Its scope: a published `yellowfin:gnome` image, copies signed
   with a throwaway key, served from a registry on the runner. It does not show
   that any published tag carries the release-key signature (condition 1).
3. Users must be told that older tags without a key signature, and `-candidate`
   tags, are refused once enforcement is on. **Met.** The notice is in
   [Verify TunaOS artifacts](docs/VERIFY-ARTIFACTS.md#devices-do-not-check-the-release-key-signature-yet),
   [`docs/USER-GUIDE.md`](docs/USER-GUIDE.md) and
   [`docs/IMAGE-TAGS.md`](docs/IMAGE-TAGS.md), next to the
   `--enforce-container-sigpolicy` commands. It sets no date.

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
- Preinstalled Flatpak apps come from Flathub and FlatPark over GPG-signed
  remotes. These are the signing keys of those projects, not TunaOS keys. The
  FlatPark key is pinned by fingerprint in `tunaos.toml`. The image build fails
  for a remote with no signature requirement. TunaOS runs no Flatpak remote of
  its own.

## Disclosure Policy

We follow coordinated disclosure:
1. Reporter submits vulnerability privately
2. We investigate and develop a fix
3. Fix is deployed to new builds
4. Advisory is published after deployment

See [`docs/AGENT_GUIDE.md`](docs/AGENT_GUIDE.md) for full build architecture details.
