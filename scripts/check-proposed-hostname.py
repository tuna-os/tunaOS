#!/usr/bin/env python3
"""Pass only if every requested installer walkthrough proposed a branded hostname (#5533).

Usage: check-proposed-hostname.py <dir> <matrix>

<matrix> is the smoke job's matrix, {"include": [{"variant": …, "flavor": …}]}.
Each leg in it must have a walkthrough-<flavor>.json under <dir> with a branded
`proposed_hostname`. A leg can stop before its walkthrough, or upload nothing,
so a missing report fails too. The walkthrough only reports the value; this
turns it into an exit status, so a job conclusion carries the answer.
"""

import json
import sys
from pathlib import Path


def find_report(directory, variant, flavor):
    """The `proposed_hostname` holder for one leg, or None if it has no report."""
    name = f"walkthrough-{flavor}.json"
    path = directory / f"installer-smoke-{variant}-{flavor}" / name
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    # download-artifact v8 gives a lone matching artifact no directory. The file
    # name does not say which variant wrote it, but a measured report does.
    path = directory / name
    if path.is_file():
        report = json.loads(path.read_text(encoding="utf-8"))
        proposed = report.get("proposed_hostname")
        if proposed is None or proposed["variant"] == variant:
            return report
    return None


def check(directory, legs):
    if not legs:
        print("::error::no smoke leg was requested: the matrix is empty")
        return 1
    if not any(directory.rglob("walkthrough-*.json")):
        print(f"::error::no walkthrough-*.json under {directory}: the walkthrough did not run")
        return 1
    failed = False
    for leg in legs:
        variant, flavor = leg["variant"], leg["flavor"]
        cell = f"{variant}:{flavor}"
        report = find_report(directory, variant, flavor)
        if report is None:
            print(f"::error::{cell}: not measured: no walkthrough-{flavor}.json from this leg")
            failed = True
            continue
        proposed = report.get("proposed_hostname")
        if proposed is None:
            print(f"::error::{cell}: not measured: no Hostname row read")
            failed = True
            continue
        value, classification = proposed["value"], proposed["classification"]
        print(f"{cell}: proposed hostname {value} ({classification})")
        if classification != "branded":
            print(f"::error::{cell}: installer proposes {value}, "
                  f"expected {variant} or {variant}-xxxx")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    # An empty string is what a failed generate-matrix job leaves behind.
    sys.exit(check(Path(sys.argv[1]), json.loads(sys.argv[2] or "{}").get("include", [])))
