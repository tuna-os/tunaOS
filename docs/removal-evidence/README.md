# Package removal evidence

One record for each cell that wants `remove` in `tunaos.toml`
([RFC 017](../rfc/rfc017-protected-package-removal.md), `PR-8` of the
[specification](../../.spektacular/specs/20261024100000-protected-native-package-removal.md)).
No variant is admitted today.

## Record

`identity` names the one cell that all six results belong to: `flavor`,
`platform`, `source_commit`, `config_sha256`, `base_image_digest`,
`repository_snapshot` and `tool_versions`.

| Level in `levels` | Proof |
|---|---|
| `source-tests` | Parser, resolver and adversarial source tests |
| `native-transaction` | Solver and disposable-root transaction, with inventories and the protected set |
| `image-build` | Real image build that consumes the removal and passes the image checks |
| `boot-login` | Boot and login of that image |
| `install-detached-boot` | Install to a separate target, then boot it with the media detached |
| `update-rollback` | Update to a newer deployment, then roll back |

Each level has a `result` (`pass`, `fail` or `not-run`) and a `run_id`, the
GitHub Actions run that shows it. Only `pass` with a run id counts. A skipped,
waived or stale result is `not-run`.

## Admission

After a maintainer reviews a record, add the variant to `REMOVAL_ADMISSION` in
`scripts/lib/tunaos_config.py`. The value is the record path, for example
`docs/removal-evidence/yellowfin.json`. `tests/test_removal_admission.py` fails
if any level or identity field is missing. If an input in `identity` changes,
set the results to `not-run` and remove the entry.
