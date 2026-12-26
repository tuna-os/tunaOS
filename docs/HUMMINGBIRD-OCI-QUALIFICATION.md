# Hummingbird OCI package repo qualification

**Status: not run.** Nothing is qualified by this page or by merging the harness.
Boot evidence is **not run** either, and the harness does not collect it yet.

[#5926](https://github.com/tuna-os/tunaos/issues/5926) asks whether a fresh
consumer can build the Hummingbird x86_64 desktops from the signed repository
`ghcr.io/tuna-os/tunaos-packages:hummingbird-x86_64`. Image builds do not read
it today: they read `tunaos-repo/hummingbird-20251124-x86_64` through
[the GHCR shim](adr/0019-packages-from-ghcr.md). This harness changes neither
`tunaos.toml`, the Containerfiles nor any image pin.

## Run it

```bash
gh workflow run qualify-hummingbird-oci.yml --ref <branch>
# one flavor, one exact digest
gh workflow run qualify-hummingbird-oci.yml --ref <branch> \
  -f flavors='["gnome"]' -f digest=sha256:<digest>
```

It pushes, signs and publishes nothing.

## What it does

The live tag is resolved to a digest once. Each flavor (`cosmic`, `gnome`,
`tuna`) is then built twice from the same commit, on two runners with no layer
cache:

| Arm | `hummingbird/20251124-x86_64/` is read from |
|---|---|
| control | the `tunaos-repo` mirror on GHCR, as production builds do |
| candidate | the OCI repository, verified and then served by `ghcr-repo-shim.py --local` |

The issue asks for a comparison with "the current R2-backed build". The R2
bucket was deleted on 2026-12-19, so the control arm replaces it.

Before the candidate builds, these must all pass, with no unsigned fallback:

1. `cosign verify` for the identity
   `tuna-os/tunaos-packages/.github/workflows/publish-build-chain-rpms.yml@refs/heads/main`.
2. The producer's transport tool, pinned by commit and SHA-256.
3. `repomd.xml.asc` and every RPM signature against
   `experiences/tuna/tideforge-public.gpg`.

The candidate also fails if its shim log shows a read of the mirror, or if it
built without one file served from the override.

The transport pin is newer than the one in `rpm_rehearsal.json`. The live tag
has two layers (repodata, then the whole tree), and the older tool accepts one.

## Read the result

| Verdict | Meaning |
|---|---|
| `same-package-set` | Both arms built; `rpm -qa` (name, EVR, arch) is equal |
| `package-set-differs` | Both arms built; the lists are in the comparison artifact |
| `candidate-only-failure` | The candidate build failed and the control built |
| `control-only-failure` | The control build failed and the candidate built |
| `both-arms-failed` | Neither built, so the candidate repository is not isolated as the cause |
| `harness-error` | Verification, isolation or evidence collection failed |

Only `same-package-set` passes. Both arms also read live upstream repositories,
so a difference in a package that TunaOS does not build can be upstream drift.

Artifacts (30 days): the digest, Cosign output, shim logs, build log,
`rpm-qa.tsv` and `status.json` of each arm, and `comparison.json` per flavor.

## Still required by #5926

- A run of this workflow, with its run id recorded here.
- Boot evidence: the existing boot gate on the candidate images (a later slice).
