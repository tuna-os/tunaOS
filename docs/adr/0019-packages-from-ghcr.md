# ADR 0019: Image builds read the tunaOS package repositories from GHCR

- Status: accepted
- Date: 2026-12-20
- Context: [r2-exit.md](../r2-exit.md), [PACKAGE-SOURCING.md](../../PACKAGE-SOURCING.md),
  tunaos-packages `docs/R2-GHCR-MIGRATION.md`

## Context

On 2026-12-19 the owner deleted the R2 bucket behind `repo.tunaos.org`, and
the DNS record went with it. Every image build that reads a tunaOS package
repository failed: the hummingbird base, and the desktop sections that name a
`repo.tunaos.org` prefix (dnf, zypper, apt, pacman and portage).

The bytes were not lost. Since 2026-12-12 the `repo.tunaos.org` Worker served
every path from a public GHCR artifact, `tuna-os/tunaos-repo/<prefix>:current`
on ghcr.io, and read nothing from R2. Each artifact is an OCI index. Each layer
of its manifests is one file, and its `org.opencontainers.image.title`
annotation is the file's path under the prefix. Only the HTTP front door went
away.

The `ghcr-shim` Worker at `relay.tunaos.org` relays only the registry API
(`/token`, `/v2/.../manifests`, `/v2/.../blobs`) for the browser ISO builder.
It does not serve repository paths. The owner's direction is that packages come
from GHCR, with no new Cloudflare resources.

## Options

1. **Pull each repository with `oras` into a local directory, and use `file://`.**
   This is the `gnome50-el10-packages` pattern. It fails on size: the
   hummingbird family is about 32 GB, and a build needs a few hundred MB of
   it.
2. **Serve package paths from `relay.tunaos.org`.** This changes another
   repository's Worker, and keeps every build dependent on Cloudflare.
3. **Run the old Worker's logic on the build host.** A small HTTP shim maps a
   repository path to its GHCR artifact and file, and streams the blob. Package
   managers fetch only what they need.

## Decision

Option 3.

- `scripts/ghcr-repo-shim.py` is the shim, using the Python standard library
  only. `scripts/ghcr-repo-routes.json` is a copy of `GHCR_ROUTES` from
  tunaos-packages `workers/wrangler.toml`. Path handling matches
  `repo-proxy.ts`: the same `/repo/<rel>/<arch>/` rewrite and key aliases. A
  path with no route is a 404. A registry failure is a 502. There is no
  fallback.
- `scripts/build-image-inner.sh` starts the shim on port 8735, and passes
  `--add-host tunaos-repo.internal:<host>` to both builder calls. The shim stops
  when the build script exits.
- Config keeps the canonical `https://repo.tunaos.org/...` URLs. They name the
  repository, and tests pin them. Every writer maps a URL with `tunaos_repo_url`
  or `tunaos_repo_filter` (`build_scripts/lib/tunaos-repo.sh`) as it writes a
  repo file. When `lib.sh` is sourced inside a build, it also points repo files
  already shipped in the base image at the shim. Overlay and chained builds
  need this.
- `Containerfile.final` runs `tunaos-repo.sh restore`. A published image
  carries the same repo definitions it did before. Pull-request builds skip
  that stage, and publish nothing.

## Trust

Nothing about signatures changes. RPM repositories keep `gpgcheck=1`. apt keeps
`signed-by`. pacman keeps `SigLevel = Required`. portage keeps
`verify-signature = true`. The shim serves `/public.gpg` only when GHCR's bytes
equal the committed `experiences/tuna/tideforge-public.gpg` (fingerprint
`4E5CC9F8B3B521793D95266E629BE6EA45188366`). If the bytes differ, it answers
502, so a changed registry object cannot swap the RPM trust root.

Each artifact's tag resolves to a digest once per build, and the shim logs
that digest. One build therefore reads one snapshot of a repository.

The plain-HTTP hop exists only between the build container and its own
host. The shim reaches ghcr.io over HTTPS.

## Consequences

- Image builds have no R2 or Cloudflare dependency for packages.
- Anything else that reads `repo.tunaos.org` is still broken: booted hosts,
  `contrib/*.repo`, and `install.sh` in tunaos-packages. That is the
  user-facing half, decided in tunaos-packages. The same shim runs on a
  workstation:

  ```
  python3 scripts/ghcr-repo-shim.py --port 8735
  ```

  Then point the repo file at `http://127.0.0.1:8735/`.
- When tunaos-packages adds a route, copy it into `scripts/ghcr-repo-routes.json`.
  `tests/test_packages_come_from_ghcr.py` fails when a URL that a build reads
  has no route.
