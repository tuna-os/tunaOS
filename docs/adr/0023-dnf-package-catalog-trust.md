# ADR 0023: Trust for dnf package catalogs

- Status: accepted. hive-lite ruled on the maintainer's behalf on 2027-01-01.
- Date: 2027-01-01
- Issue: [#6676](https://github.com/tuna-os/tunaos/issues/6676)
- Related: [PACKAGE-AUTHORING.md](../PACKAGE-AUTHORING.md),
  [BASE-PACKAGE-SEARCH.md](../BASE-PACKAGE-SEARCH.md)

## Context

Package search and portable `add` cover `flounder:base`, `flounder:kde`,
`flounder:xfce` and `grouper:gnome` on `linux/amd64`, all apt. The catalog
validator in `scripts/lib/package_catalogs.py` accepts only the apt family.
`yellowfin:gnome` (dnf, `linux/amd64`) is the next cell. Unlike an apt suite,
its repositories do not share one trust mechanism.

## Repositories that configure `yellowfin:gnome` on amd64

Derived from the checkout. "Unproven" means the checkout does not let us
measure it.

| Source | Where it is set | Metadata trust available |
|---|---|---|
| AlmaLinux base repos (`baseos`, `appstream`, and whatever else the base image enables) | `base_image` of `yellowfin` in `tunaos.toml` (`almalinux-bootc:10`, digest-pinned) | Unproven: the repo files live in the base image, not in this checkout. |
| `crb` | `build_scripts/10-base-packages.sh`: `crb enable`, `dnf config-manager --set-enabled crb` | Same as the AlmaLinux base repos. Unproven. |
| EPEL | `10-base-packages.sh`: `dnf install epel-release`, `--set-enabled epel` | Fedora metalink `repomd.xml` SHA-256 over HTTPS (transport trust). `repo_gpgcheck` is unproven. |
| negativo17 `epel-multimedia` | `10-base-packages.sh`: repo file fetched from `https://negativo17.org/repos/epel-multimedia.repo`; key `build_scripts/keys/RPM-GPG-KEY-negativo17` | No signed `repomd.xml.asc`: its repo file sets `repo_gpgcheck=0`. Package signatures only. |
| RPM Fusion free (fallback when negativo17 does not answer) | `10-base-packages.sh`: `rpmfusion-free-updates.repo`, metalink `mirrors.rpmfusion.org`, key `build_scripts/keys/RPM-GPG-KEY-rpmfusion-free-el-10` | Metalink SHA-256 over HTTPS. Whether it publishes a `repomd.xml.asc` is unproven. |
| Tailscale stable | `build_scripts/20-packages.sh`: `https://pkgs.tailscale.com/stable/centos/10/tailscale.repo`, disabled by default and enabled for one install | Whether it publishes a `repomd.xml.asc` is unproven. |
| `gnome50-el10-packages` | `[[desktops.gnome.packages.el10.repos]]` in `tunaos.toml` (`file:///run/gnome50-el10-packages`, priority 1, `unsigned = true`); image pinned by digest in `image-versions.yaml`, mounted by `Containerfile.el10` | OCI digest pin. |

`[desktops.gnome.packages.el10]` adds groups and package names, and no other
repository. `Containerfile.el10` adds no repository of its own.
`utah-packages` and `repo.tunaos.org/hummingbird` belong to hummingbird, not to
this cell.

## Decision

Each source gets the strongest trust it offers. A result names that trust per
source. A weaker level is never shown as a stronger one.

1. **Signed metadata.** Where a repository publishes `repomd.xml.asc`: verify
   it against a vendored key and the full 40-hex primary fingerprint.
2. **OCI digest pin.** For the local `gnome50-el10-packages` repository, the
   digest in `image-versions.yaml`.
3. **Transport trust.** For EPEL: the `repomd.xml` SHA-256 from the Fedora
   metalink, over HTTPS. This is labelled *transport trust*, not a signature.
4. **Unauthenticated metadata.** For a source with neither (negativo17): HTTPS
   from a reviewed host only. This is labelled *unauthenticated metadata*.

Levels 3 and 4 may serve a read-only name search only, never silently.
`plan`, `add` and `--write` stay unsupported for dnf cells until a dnf
transaction check exists.

In every case the `repomd.xml` fixes the primary index: its location, size and
SHA-256 are read from the verified `repomd.xml`, and the primary bytes are
checked against them.

`scripts/lib/dnf_metadata.py` holds the offline primitives: `repomd.xml`
against a SHA-256 or a detached signature, the primary entry, the primary
bytes, and the accepted hashes from a metalink. All fail closed.

This ADR registers no yellowfin target and changes nothing the CLI accepts.
`yellowfin:gnome` stays **not covered**.

## Alternative weighed

Signed sources only. It keeps one trust level, but negativo17 is unsigned and
the AlmaLinux and Tailscale metadata are unproven, so `yellowfin` would stay
uncovered. Rejected: a search that says plainly which level each hit has is
more useful than no search, provided it cannot drive an `add`.

## Consequences

- A later change can register the catalog and a dnf collector on top of these
  primitives. It must label each source's trust in its output.
- Unproven rows above need a measurement (the base image's repo files, and
  whether EPEL, RPM Fusion and Tailscale publish `repomd.xml.asc`) before they
  may claim signed trust.
- A dnf transaction check is the condition for `plan`, `add` and `--write`.
