# Fork config v1 conformance corpus

Shared fixtures for #3475 for the fork branding boundary: `[project]`,
`[defaults.branding]` and the `codename` and `branding` of each variant in a
primary `tunaos.toml`, `schema_version` 1. The validator is
`scripts/lib/tunaos_config.py`. `tests/test_fork_config_conformance.py` runs
each case through the public CLI, `scripts/config.py`. Nothing is built, pulled or run.

Each directory is one case:

- `tunaos.toml`: a complete config for the fictional fork Acme OS.
- `case.json`: a one-line `description` and the `command` that decides the case
  (`validate` or `generate-variant-identity`).
- `expected.json`: the normalized identity, or
  `{"rejected": "<stable substring of the ERROR line>"}` (exit code 1).

The normalized identity has `project`, `branding` (the defaults) and `variants`.
Inherited values are filled in: a variant without `plymouth` gets the default
one. An absent `countme_*` value is `""`, which means that the image sends no
reports. The test reads these values from the generated `identity.env` and
`variant-identity.tsv`, the files that image builds use.

To add a case, add a directory with these files and write the expected result
from the rule, not from the output of the tool. If the meaning of an existing
case changes, make a new schema version and a new corpus directory.
