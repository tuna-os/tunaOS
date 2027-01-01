# Installing TunaOS

Everything below the quick start that used to live on the front page: building
your own media, switching an existing system, verifying images,
and registry authentication. For choosing an image, day-2 updates, rollbacks
and apps, start with the [User Guide](USER-GUIDE.md).

TunaOS does not publish ISO files. You make the installer yourself, from the
published images, with Escape Hatch or in your browser.

## Make a USB installer

[Escape Hatch](https://github.com/tuna-os/escape-hatch#download) is the desktop app for Windows, macOS and Linux. It fetches the
installer image for your variant and desktop, writes it to a USB drive, and
reads the drive back to check it.

This installer medium is the default way to install TunaOS
([ADR 0018](adr/0018-image-installer-suite-and-fisherman-retirement.md#amendment-2026-12-17-the-medium-is-the-default)).
CI signs each one after it passes the full install test. It is for amd64
computers. If your variant and desktop have no installer image yet, build your
own ISO as shown below.

## Move from Windows without a USB drive

Escape Hatch can also move a Windows computer to TunaOS. Open it and choose
**Move this computer to TunaOS**. Its
[migration notes](https://github.com/tuna-os/escape-hatch/blob/main/docs/migrators.md)
say what is supported.

## Build your own ISO or VM image

**In your browser — no tools, no root, nothing uploaded:**

**[🛠️ iso.tunaos.org](https://iso.tunaos.org)** — point it
at any TunaOS image (or your own bootc image), pick your flatpaks, and it
authors a bootable live ISO entirely in WebAssembly using the same
[tacklebox](https://github.com/tuna-os/tacklebox) engine CI uses.
[User guide](https://tunaos.org/docs/iso-builder).

**Or locally with [tacklebox](https://github.com/tuna-os/tacklebox):**

```bash
# ISO (requires root)
sudo tacklebox build --iso tunaos-yellowfin-gnome.iso \
  --bootable-environment-image ghcr.io/tuna-os/yellowfin:gnome \
  --bootable-environment-desktop gnome \
  --output-base .build/iso
```

Or use the included helper script:

```bash
sudo ./scripts/build-iso-tacklebox.sh yellowfin gnome ghcr gnome
```

For QCOW2 VM images, use bootc directly:

```bash
# QCOW2 (VM image)
sudo bootc image build-to-qcow2 \
  --output-format qcow2 \
  ghcr.io/tuna-os/yellowfin:gnome
```

## Switch an existing system

If you're already running a compatible bootc system:

```bash
sudo bootc switch ghcr.io/tuna-os/yellowfin:gnome
```

## Adoption reports

Installed systems send one weekly adoption report: image variant, flavor,
CPU type and a broad age bucket. No account, no device ID. Reports are on
by default; `sudo tunaos-countme disable` opts out and survives upgrades
and image switches. Unattended installs can pre-disable reports before
first boot. Details: [COUNTME.md](COUNTME.md).

## Verifying downloads

TunaOS images are keylessly signed (Sigstore Cosign, GitHub Actions OIDC
identity) and published with SBOMs, so you can verify what you're running
instead of trusting it blindly. You need no key or password to verify.

There is no ISO signature to check, because TunaOS publishes no ISO. If you
built an ISO, verify the container image that you built it from.

**Container images** are signed by digest, with a signed SPDX SBOM
attestation attached to each platform image:

```bash
digest=$(skopeo inspect docker://ghcr.io/tuna-os/yellowfin:gnome | jq -r .Digest)
cosign verify "ghcr.io/tuna-os/yellowfin@${digest}" \
  --certificate-identity \
    "https://github.com/tuna-os/tunaOS/.github/workflows/reusable-build-image.yml@refs/heads/main" \
  --certificate-oidc-issuer \
    "https://token.actions.githubusercontent.com"
```

Full commands, the SBOM-attestation example, and the exact trust boundary
(which identities/issuers are accepted and why) are in
[VERIFY-ARTIFACTS.md](VERIFY-ARTIFACTS.md).

## Container registry authentication

Images are published on GitHub Container Registry (GHCR). To pull images with
`bootc` or `podman`:

```bash
# Authenticate to GHCR (requires a GitHub personal access token with read:packages scope)
echo "$GITHUB_TOKEN" | podman login ghcr.io -u YOUR_USERNAME --password-stdin

# Or use the GitHub CLI
gh auth token | podman login ghcr.io -u YOUR_USERNAME --password-stdin
```

See [GitHub Container Registry docs](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)
for more details.

### Troubleshooting: `501 Unsupported client range` on pull

The production publisher in `reusable-build-image.yml` uses plain `zstd`
to avoid failures from GHCR multi-range requests. Older or separately produced
`zstd:chunked` images can still fail on clients without a full-blob fallback:
GHCR has returned `501` for their multi-range HTTP requests. The failure is:

```
Error: copying system image from manifest list: partial pull of blob sha256:...:
read zstd:chunked manifest: fetching partial blob: received unexpected HTTP status: 501 Unsupported client range
```

If you hit this, disable partial/chunked pulls client-side in
`/etc/containers/storage.conf`:

```toml
[storage.options.pull_options]
enable_partial_images = "false"
```

Tracked in [tuna-os/tunaos#579](https://github.com/tuna-os/tunaos/issues/579).
