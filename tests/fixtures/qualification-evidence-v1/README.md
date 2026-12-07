# Qualification evidence v1 conformance corpus

Shared fixtures for #3475 for the installer evidence boundary: the
`schemaVersion` 1 reuse receipt that `scripts/qualification-evidence.py
verify-reuse` checks (schema: `schemas/qualification-reuse-v1.schema.json`).
`tests/test_qualification_evidence_conformance.py` runs each case through that
public CLI. Nothing is built, pulled or run.

Each directory is one case:

- `producer.json`: the producer receipt (`--producer`).
- `current.json`: the current inputs (`--current`).
- `case.json`: a one-line `description`.
- `expected.json`: the exact decision that the tool writes on success, or
  `{"rejected": "<stable substring of the ERROR line>"}` (exit code 2).

To add a case, add a directory with these files and write the expected result
from the rule, not from the output of the tool. If the meaning of an existing
case changes, make a new schema version and a new corpus directory.
