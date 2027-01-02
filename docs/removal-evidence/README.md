# Package removal evidence

One record for each variant that wants `remove` in `tunaos.toml`
([RFC 017](../rfc/rfc017-protected-package-removal.md), `PR-8` of the
[specification](../../.spektacular/specs/20261024100000-protected-native-package-removal.md)).
No variant is admitted today.

## Real-image build check

`.github/workflows/removal-build-check.yml` (manual, read-only, nothing
published) builds the stock base of `yellowfin` and `grouper`, then two images
from it through `build_scripts/30-image-packages.sh`, with a temporary
`image-packages.tsv` (`scripts/removal-build-check.py`). A safe removal must
succeed and write `usr/share/tunaos/package-removal.tsv`; a protected package
(`bootc`) must fail with `::error::protected`. Any other code, alone or alongside `protected`, fails the leg.
Grouper's stock base ends in `build_scripts/bootc/mount-system.sh`, which runs
`rm -rf /var`. The check recreates apt's state directories
(`/var/lib/apt/lists/partial`, `/var/cache/apt/archives/partial`, `/var/log/apt`)
in its derived Containerfile, so `apt-get update` can run. No build script or
protection changes.
This is the `image-build` level's removal proof, not a record: a run id goes
into a record only after a maintainer reviews it.

Unproven expectation, from reading the source and not from a run: Grouper
copies `bootc` from the `bootc-builder` stage (`Containerfile.ubuntu`), so
`/usr/bin/bootc`, a base contract item, has no dpkg owner. Both Grouper cases
are then likely to stop with `contract-unowned`, and the protected case would
fail the leg. The run measures this; no protection is changed to pass it.

## Record

A record is `docs/removal-evidence/<variant>.json` with `variant`, `family`
(`dnf` or `apt`, the package manager of that variant) and `cells`. Each entry of
`cells` has its own `identity` and `levels`, for one flavor on one platform.
An empty list means that no cell has evidence.

`identity` names the inputs that all results of the cell belong to. A
placeholder such as `unknown` or `not-run` is not accepted.

| Field | Form |
|---|---|
| `flavor` | A flavor of the variant in `tunaos.toml` with `build_image = true` |
| `platform` | A platform that this flavor builds |
| `source_commit` | 40 lowercase hex characters |
| `config_sha256` | SHA-256 of `tunaos.toml`, 64 lowercase hex characters |
| `base_image_digest` | `sha256:` and 64 lowercase hex characters |
| `repository_snapshot` | `sha256:` and 64 lowercase hex characters: one digest over the enabled repository snapshots |
| `tool_versions` | An object of tool name to version. Each version starts with a digit. It names the package manager (`dnf` or `apt`) |

| Level in `levels` | Proof |
|---|---|
| `source-tests` | Parser, resolver and adversarial source tests |
| `native-transaction` | Solver and disposable-root transaction, with inventories and the protected set |
| `image-build` | Real image build that consumes the removal and passes the image checks |
| `boot-login` | Boot and login of that image |
| `install-detached-boot` | Install to a separate target, then boot it with the media detached |
| `update` | Update to a newer deployment |
| `rollback` | Roll back or recover to the prior deployment |

Each level has a `result` (`pass`, `fail` or `not-run`) and a `run_id`, the
GitHub Actions run that shows it. Only `pass` with a run id counts. A skipped,
waived or stale result is `not-run`.

## Admission

`REMOVAL_ADMISSION` admits a whole variant. The record must thus have a passing
cell for every flavor and platform that the variant builds. Evidence for one
cell admits nothing.

After a maintainer reviews a record, add the variant to `REMOVAL_ADMISSION` in
`scripts/lib/tunaos_config.py`. The value is the record path, for example
`docs/removal-evidence/yellowfin.json`. `tests/test_removal_admission.py` fails
if a cell, level or identity field is missing or not in its form. If an input in
`identity` changes, set the results of that cell to `not-run` and remove the
entry.
