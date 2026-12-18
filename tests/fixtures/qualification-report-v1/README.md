# Qualification report v1 conformance corpus

Shared fixtures for #3475 for the installer evidence boundary: the public
report that `scripts/qualification-evidence.py report` builds from a context
and an event stream (`schemaVersion` 1, schema
`schemas/qualification-report-v1.schema.json`). The reuse receipt has its own
corpus in `../qualification-evidence-v1/`.
`tests/test_qualification_report_conformance.py` runs each case through the
public CLI. Nothing is built, pulled or run.

Each directory is one case:

- `context.json`: the context (`--context`).
- `events.ndjson`: the exact bytes of the event stream (`--events`).
- `case.json`: a one-line `description`.
- `expected.json`: the exact report that the tool writes, or
  `{"rejected": "<stable substring of the ERROR line>"}` (exit code 2) when the
  context is invalid.

A bad event does not fail the tool. A case whose name ends in `-diagnostic`
expects a report with `releasePass` false and a last `diagnostics` assertion
that failed. The report never repeats the bad line.

To add a case, add a directory with these files and write the expected result
from the rule, not from the output of the tool. If the meaning of an existing
case changes, make a new schema version and a new corpus directory.

The walkthrough JSON and `recipe.json` have no version or schema today, so
they have no corpus yet.
