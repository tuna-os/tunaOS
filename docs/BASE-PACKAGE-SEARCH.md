# Search configured target packages

The optional `package_catalogs` table in `tunaos.toml` describes read-only,
trusted package-index collectors. It does not change image builds, package
policy, or installer trust.

The supported adapter covers the whole repository set of the `flounder` `base`,
`kde`, and `xfce` targets on `linux/amd64`. That set is the three repositories
seen in the Debian trixie base (pinned), and the Tailscale repository that
`build_scripts/20-packages.sh` adds. Those desktop profiles add
no repositories. GnuPG must already be installed; the command never installs it.

It also covers `grouper:gnome` on `linux/amd64` (catalog `ubuntu-resolute`).
That set is the four suites of the pinned Ubuntu resolute base (`resolute`,
`-updates`, `-backports`, `-security`, each with `main`, `restricted`,
`universe` and `multiverse`), and the Tailscale `noble` repository that
`build_scripts/20-packages.sh` adds on every Ubuntu.

Not covered: `yellowfin:gnome` and every other dnf cell, every other Grouper
flavor (`base` too), Stingray, Gurnard, every other variant, and arm64.
How dnf sources will be trusted: [ADR 0023](adr/0023-dnf-package-catalog-trust.md).

```sh
python3 scripts/search-base-packages.py htop \
  --catalog ubuntu-resolute --variant grouper --flavor gnome \
  --release resolute --platform linux/amd64
```

```sh
python3 scripts/search-base-packages.py htop \
  --catalog debian-trixie --variant flounder --flavor kde \
  --release trixie --platform linux/amd64
```

All configured sources (four for Flounder, five for Grouper) must authenticate before the command prints any result. Each
source reports its role, metadata URL, signed release, native architecture,
signed and retrieval timestamps, metadata and index SHA-256 digests, signers,
and freshness result. The Tailscale source also reports the fetched declaration
and trust-key digests after both match the reviewed bytes. A missing source,
stale metadata, changed image or configuration file, invalid signature, wrong
release or architecture, partial index, or unsupported target fails the whole
search. There is no add or write option.

`configuration_observed_at` names the reviewed extraction that binds the
collector to the effective target. The observation pins
the Containerfile of the target (`Containerfile.debian`, or
`Containerfile.ubuntu` with `build_scripts/ubuntu-kernel.sh`),
`scripts/resolve-image.sh`, the invoked `build_scripts/10-base-packages.sh`, the
sourced `build_scripts/lib.sh` and `build_scripts/lib/packages.sh`,
`build_scripts/20-packages.sh`,
`build_scripts/30-image-packages.sh`, `build_scripts/lib/image-packages.sh` and
`build_scripts/desktop/install-desktop.sh` by file hash.

The observation has no hash for image-wide package additions
(`[defaults.packages]` and `[variants.<v>.packages]` in `tunaos.toml`). On apt
they install plain names from the repositories above, so adding a name needs no
refresh. Binding fails, and
refresh refuses, when `build_scripts/lib/image-packages.tsv` gives the target a
repository row, or a name that apt could read as an option, suite or file.

It pins two more inputs by extract hash, not file hash. The extract of
`scripts/build-image-inner.sh` is everything before its rechunk pass. The
extract of `image-versions.yaml` is the `common` image entry. Renovate edits the
other keys of that file daily, and no covered stage uses them to set a package
source. `tests/test_package_catalogs.py` lists every reader of the file and
fails when a new one appears.

The observation lists
the APT source and trust files under `system_files`. It records the common image,
pinned by digest, whose `/system_files/shared` tree the build copies into the
target. For `grouper:gnome`, the `gnome` stage of `Containerfile.ubuntu` also
copies the `/system_files/bluefin` tree. Before you accept a new `common`
digest, check each copied tree for APT sources and keys.

The collector also
reads the selected desktop policy from the same parsed `tunaos.toml`. If a
source path, source script, copied file, common image, enabled target, or
desktop repository changes, the observation and adapter need a reviewed update.
When Renovate changes the digest of the base image,
`scripts/observe-package-base.py` observes the new base image again. Then
`scripts/refresh-package-observation.py` refreshes the target observation.
Catalog assertions alone do not make a repository part of an authenticated
target.

## Native adapter inventory

A package-index reader and trusted collection are separate
capabilities. The offline parser can read all formats below, but only the
listed collector may fetch and authenticate configured repositories.

| Native manager | Index format | Trusted configured-source collector |
|---|---|---|
| apt | Debian `Packages` | Supported for reviewed flounder trixie `base`/`kde`/`xfce` and grouper resolute `gnome`, amd64 |
| dnf | RPM `primary.xml` | Unsupported; no repository-set/trust adapter |
| pacman | repository database | Unsupported; no repository-set/trust adapter |
| zypper | RPM `primary.xml` | Unsupported; no repository-set/trust adapter |
| portage | Gentoo ebuild tree | Unsupported; no repository-set/trust adapter and ebuilds are never executed |

Other Flounder flavors also fail closed. `tuna` adds Tideforge. NVIDIA flavors
enable more Debian components. Disabled GNOME is not an enabled build target.
Asahi changes sources in an overlay. Each needs its own reviewed source-set
coverage before the collector may claim a complete target.

## Scope

Output reports `coverage: configured-target`,
`cell_coverage_complete: true`, and `add_supported: false`. Complete means that
the collector authenticated every package repository configured for the
selected target. It does not mean that dependencies solve, a transaction
succeeds, a package is installed, or an image boots. Search never invokes apt,
installs packages, executes ebuilds, or edits configuration. Transaction and
installed-package receipts remain separate downstream checks.

The bootc toolchain and other downloaded build artifacts are not package
repositories and are outside this index collector. A later overlay or a runtime
repository is likewise not silently attributed to these stage-1/stage-2
targets.

## Trust and freshness

The base observation binds the immutable OCI index, platform manifest, layer
identities, source-file inventory, OS identity, and the bytes of the Debian or
Ubuntu public keys. The target observation binds the reviewed build-source extraction
and source configuration files. Both observations are hash-pinned in
`tunaos.toml`. Reviewers checked both extractions; they are claims, not
signatures.

The collector checks metadata of the repositories against the bytes of
vendored public keys and full primary fingerprints. See
[public key provenance](../config/package-keys/README.md). For the mutable
Tailscale endpoints, search does bounded reads of the declaration and public
key. It needs byte identity with the reviewed hashes before it accepts the
signed metadata. It never imports fetched keys into a user key store or
changes system trust.

Acquisition uses bounded HTTPS reads restricted to reviewed hosts. Debian and
Ubuntu indexes use by-hash paths with signed SHA-256 digests. Tailscale does not
publish by-hash, so its direct `Packages.gz` paths must match the size and
SHA-256 in the verified InRelease. XZ output/dictionary and gzip output have
explicit limits. The collector emits output only after every source completes.

Debian stable metadata can omit `Valid-Until`; the base observation pins its
exact signed envelope. Debian updates and security metadata must have a signed
expiry, no later than seven days after the signed `Date`. Ubuntu publishes no
`Valid-Until`: the `resolute` release envelope is pinned, and the three moving
suites use the signed `Date` with the same seven-day limit. Tailscale publishes no
`Valid-Until`; its signed `Date` has a seven-day maximum age. All sources reject
dates over ten seconds in the future. Correct local time is required.

## Refresh contract

After a change to the image or the effective package-source configuration,
lookup fails until a reviewer refreshes the observations. Structural
configuration validation and image builds do no network or freshness checks.

Refresh is intentionally manual. Inspect the exact OCI image and effective
source inventory, check the public trust material, authenticate all metadata, and
record the new identities. A source or key change needs separate review. A
failed signature never triggers key retrieval. The collector has no write or
automatic trust-refresh path.

A Renovate bump of any other `image-versions.yaml` key, an edit to the
rechunk pass of `scripts/build-image-inner.sh`, and a new image-wide package
name need no refresh. Any edit to a pinned file, a `common` digest bump, or an
edit to the build-input part of that script needs one. After you review the
change, run the refresh command:

```sh
python3 scripts/refresh-package-observation.py --catalog debian-trixie
python3 scripts/refresh-package-observation.py --catalog debian-trixie --write
```

Run the same commands with `--catalog ubuntu-resolute` for Grouper. It also
pins `Containerfile.ubuntu` and `build_scripts/ubuntu-kernel.sh`, so a change to
a shared build script needs a refresh of both catalogs.

The first command lists each changed input and writes nothing. The second
replaces the observation file and the `target_observation_sha256` pin in
`tunaos.toml`. It needs no network. Read `git diff`, then run
this command:

```sh
python3 -m pytest tests/test_package_catalogs.py \
  tests/test_package_catalog_grouper.py tests/test_search_base_packages.py
```
