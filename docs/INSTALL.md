# Installing TunaOS

Everything below the quick start that used to live on the front page: building
your own media, switching an existing system, verifying what you downloaded,
and registry authentication. For choosing an image, day-2 updates, rollbacks
and apps, start with the [User Guide](USER-GUIDE.md).

## Install from the installer medium (default)

The image-based installer medium is the default install path for every
supported cell ([ADR 0018](adr/0018-image-installer-suite-and-fisherman-retirement.md#decision-update-2026-12-17)).
CI builds one medium for each cell. It boots those exact bytes from a CD
and from a USB disk through all seven install stages. Then it publishes
them, signed, to ghcr.io. It boots as a CD image and from a USB drive.

| Tag | Use |
|---|---|
| `ghcr.io/tuna-os/installer:<variant>-<flavor>` | The newest medium that passed, such as `albacore-gnome` or `bonito-kde-nvidia`. |
| `ghcr.io/tuna-os/installer:<variant>-<flavor>-YYYYMMDD` | One night's medium. CI keeps the five newest. |

[`installer-medium/docs/cells.md`](../installer-medium/docs/cells.md) lists
every cell. A cell that has not passed yet has no tag: use the ISO below.

With [tacklebox](https://github.com/tuna-os/tacklebox) (it checks the
signature and the qualification receipt, then writes and reads back):

```bash
sudo tacklebox write-medium ghcr.io/tuna-os/installer:albacore-gnome /dev/sdX \
  --confirm-device=/dev/sdX --trust-root sigstore-root.json
```

With no special tool, check the signature, then write the chunks in the
order of the manifest:

```bash
ref=ghcr.io/tuna-os/installer:albacore-gnome
digest=$(skopeo inspect --raw "docker://$ref" | sha256sum | cut -d' ' -f1)
cosign verify "ghcr.io/tuna-os/installer@sha256:$digest" \
  --certificate-identity \
    "https://github.com/tuna-os/tunaOS/.github/workflows/image-installer.yml@refs/heads/main" \
  --certificate-oidc-issuer "https://token.actions.githubusercontent.com"
skopeo copy "docker://ghcr.io/tuna-os/installer@sha256:$digest" oci:medium
manifest=medium/blobs/sha256/$(jq -r '.manifests[0].digest' medium/index.json | cut -d: -f2)
# The layer order of the manifest is the disk order.
jq -r '.layers[].digest | sub("sha256:"; "medium/blobs/sha256/")' "$manifest" \
  | xargs zstd -dc | sudo dd of=/dev/sdX bs=4M conv=fsync status=progress
```

The browser builder and TunaOS Media Writer do not write the medium yet
([iso-builder#664](https://github.com/tuna-os/iso-builder/issues/664),
[iso-builder#665](https://github.com/tuna-os/iso-builder/issues/665)).

## Use a pre-built ISO (fallback)

The ISO and its recipe installer are the fallback. They stay available for
two `:stable` promotions after 2026-12-17, then retire (ADR 0018). Use them
when your cell has no published medium. Browse them on the download page:

**[📦 tunaos.org/download](https://tunaos.org/download)**

## Install from Windows (wootc)

If you are coming from Windows, you can install TunaOS directly using **[wootc](https://github.com/tuna-os/wootc)** without writing an ISO to a USB flash drive or repartitioning your disk.

- Download the installer from the [wootc releases](https://github.com/tuna-os/wootc/releases)
- Run `tunaos-installer.exe` as Administrator, select your desktop and variant, and reboot into TunaOS
- See the [Migration Guide (From Windows)](../MIGRATION.md#from-windows-wootc) and [wootc documentation](https://github.com/tuna-os/wootc) for full details

## Build your own ISO or VM image

**In your browser — no tools, no root, nothing uploaded:**

**[🛠️ tunaos.org/iso-builder](https://tunaos.org/iso-builder)** — point it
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

TunaOS images and ISOs are keylessly signed (Sigstore Cosign, GitHub Actions
OIDC identity — no project key or password) and published with SBOMs, so you
can verify what you're running instead of trusting the download blindly.

**ISOs** ship with a `.iso.sha256` checksum and a `.iso.sigstore.json`
verification bundle alongside the image:

```bash
cosign verify-blob tunaos-example.iso.sha256 \
  --bundle tunaos-example.iso.sigstore.json \
  --certificate-identity \
    "https://github.com/tuna-os/tunaOS/.github/workflows/reusable-build-artifacts.yml@refs/heads/main" \
  --certificate-oidc-issuer \
    "https://token.actions.githubusercontent.com"

expected="$(awk 'NR == 1 {print $1}' tunaos-example.iso.sha256)"
printf '%s  %s\n' "$expected" tunaos-example.iso | sha256sum --check --strict -
```

The order matters. The bundle signs the **checksum file**, not the ISO.
The first command proves the checksum came from our pipeline. The second checks
the downloaded ISO against the digest in that file. It does not use the ISO
filename. Rollback snapshots keep signed checksum bytes and use checksum-based
ISO names.

The payload is the checksum because `cosign sign-blob` reads what it signs into
memory, and an ISO above roughly 7 GiB exhausts the runner. Fedora, Debian and
Arch publish signatures over checksums for the same reason.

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
