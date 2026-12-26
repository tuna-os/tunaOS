# Publish destination v1 conformance corpus

Shared fixtures for #3475 for the image destination: `[build.publish]` in a
primary `tunaos.toml` (`schema_version` 1) and the variables that override it.
The validator is `scripts/lib/tunaos_config.py`. The resolver is
`scripts/lib/publish-destination.sh`, which also states the order of
precedence. `tests/test_publish_destination_conformance.py` validates each case
with `scripts/config.py` and then runs the resolver. Nothing is built, pushed
or pulled. The resolver needs `yq`.

Each directory is one case:

- `tunaos.toml`: a complete config for the fictional fork Acme OS.
- `case.json`: a one-line `description` and `env`, the publish variables that
  are set. The three variables `IMAGE_REGISTRY`, `REPO_ORGANIZATION` and
  `GITHUB_REPOSITORY_OWNER` are unset unless `env` names them.
- `expected.json`: the normalized destination, `{"registry": …, "namespace": …}`,
  or `{"rejected": "<stable substring of the ERROR line>"}` (exit code 1).

To add a case, add a directory with these files and write the expected result
from the rule, not from the output of the tool. If the meaning of an existing
case changes, make a new schema version and a new corpus directory.

Known gap: the validator checks `[build.publish]` only. The values of the three
variables are not validated, so no case here rejects one.

A pass on these fixtures is not build, boot or install evidence.
