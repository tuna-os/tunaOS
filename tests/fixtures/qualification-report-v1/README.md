# Qualification report v1 conformance corpus

Shared fixtures for #3475 for the qualification report boundary: the
`schemaVersion` 1 public report that `scripts/qualification-evidence.py report`
writes (schema: `schemas/qualification-report-v1.schema.json`).
`tests/test_qualification_report_conformance.py` runs each case through that
public CLI. Nothing is built, pulled or run.

Each directory is one case:

- `context.json`: the declared assertions, identities and evidence (`--context`).
- `events.jsonl`: the event stream, one JSON object on each line (`--events`).
- `case.json`: a one-line `description`.
- `expected.json`: the exact report that the tool writes on success, or
  `{"rejected": "<stable substring of the ERROR line>"}` (exit code 2, no
  output file).

A bad context is rejected. A bad event stream is not: the tool keeps the events
before the bad line, reads nothing after it, and adds a failed `diagnostics`
record (`harness` / `malformed-evidence`). That record has the timestamp of the
last good event, or `generatedAt` if there is none. It is the `firstFailure`
unless an earlier event failed. The `bad-events-*` cases cover this.

All digests, URLs, run IDs and private strings are fictional.

To add a case, add a directory with these files and write the expected result
from the rule, not from the output of the tool. If the meaning of an existing
case changes, make a new schema version and a new corpus directory.
