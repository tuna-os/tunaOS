# ADR 0019: Image builds read the tunaOS package repositories from GHCR

- Status: accepted
- Date: 2026-12-20
- Context: [r2-exit.md](../r2-exit.md), [the package source policy](../../PACKAGE-SOURCING.md),
  [tunaos-packages R2-GHCR-MIGRATION.md](https://github.com/tuna-os/tunaos-packages/blob/main/docs/R2-GHCR-MIGRATION.md)

## Context

On 2026-12-19 the owner deleted the R2 bucket behind `repo.tunaos.org`, and
the DNS record went with it. Since then, each image build fails when it reads
a repository of tunaOS packages. This includes the hummingbird base. It also
includes each desktop section that names a `repo.tunaos.org` prefix, for dnf,
zypper, apt, pacman and portage.

The bytes were not lost. Since 2026-12-12 the `repo.tunaos.org` Worker served
every path from a public GHCR artifact, `tuna-os/tunaos-repo/<prefix>:current`
on ghcr.io, and read nothing from R2. Each artifact is an OCI index. Each layer
of its manifests is one file, and its `org.opencontainers.image.title`
annotation is the file's path under the prefix. Only the HTTP host is gone.

The `ghcr-shim` Worker at `relay.tunaos.org` relays only the registry API
(`/token`, `/v2/.../manifests`, `/v2/.../blobs`) for the browser ISO builder.
It does not serve repository paths. The owner's direction is that packages come
from GHCR, with no new Cloudflare resources.

## Options

1. **Local copies.** Pull each repository with `oras`, and use `file://`.
   This is the `gnome50-el10-packages` pattern. It fails on size: the
   hummingbird family is about 32 GB, and a build needs a few hundred MB of
   it.
2. **Serve package paths from `relay.tunaos.org`.** This changes the Worker
   of another repository. Each build then still needs Cloudflare.
3. **A shim on the build host.** It runs the logic of the old Worker. It maps
   each repository path to a GHCR artifact and a file in it. Then it sends
   the blob. Package managers get only the files that they need.

## Decision

Option 3.

- `scripts/ghcr-repo-shim.py` is the shim, using the Python standard library
  only. `scripts/ghcr-repo-routes.json` is a copy of `GHCR_ROUTES` from
  tunaos-packages `workers/wrangler.toml`. The path rules are those of
  `repo-proxy.ts`: the same `/repo/<rel>/<arch>/` rewrite and key aliases. A
  path with no route is a 404. A registry failure is a 502. There is no
  fallback.
- `scripts/build-image-inner.sh` starts the shim on port 8735, and passes
  `--add-host tunaos-repo.internal:<host>` to both builder calls. The shim stops
  when the build script exits.
- Config keeps the canonical `https://repo.tunaos.org/...` URLs. They name the
  repository, and tests pin them. Every writer maps a URL with `tunaos_repo_url`
  or `tunaos_repo_filter` (`build_scripts/lib/tunaos-repo.sh`) as it writes a
  repo file. Inside a build, `lib.sh` also changes the repo files of the base
  image so that they use the shim. Overlay and chained builds need this.
- `Containerfile.final` runs `tunaos-repo.sh restore`. A published image
  carries the same repo definitions it did before. Pull-request builds skip
  that stage, and publish nothing.

## Trust

Nothing about signatures changes. RPM repositories keep `gpgcheck=1`. apt keeps
`signed-by`. pacman keeps `SigLevel = Required`. portage keeps
`verify-signature = true`.

The shim serves `/public.gpg` only when GHCR's bytes
equal the committed `experiences/tuna/tideforge-public.gpg` (fingerprint
`4E5CC9F8B3B521793D95266E629BE6EA45188366`). If the bytes differ, it answers
502.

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
