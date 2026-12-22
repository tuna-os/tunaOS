#!/usr/bin/env python3
"""Pass only if every installer walkthrough proposed a branded hostname (#5533).

Usage: check-proposed-hostname.py <dir>

Reads `proposed_hostname` from each walkthrough-<flavor>.json under <dir>.
The walkthrough only reports the value; this turns it into an exit status, so
a job conclusion carries the answer.
"""

import json
import sys
from pathlib import Path


def check(directory):
    reports = sorted(Path(directory).rglob("walkthrough-*.json"))
    if not reports:
        print(f"::error::no walkthrough-*.json under {directory}: the walkthrough did not run")
        return 1
    failed = False
    for path in reports:
        proposed = json.loads(path.read_text(encoding="utf-8")).get("proposed_hostname")
        if proposed is None:
            print(f"::error::{path.name}: not measured: no Hostname row read")
            failed = True
            continue
        value, classification = proposed["value"], proposed["classification"]
        print(f"{path.name}: proposed hostname {value} ({classification})")
        if classification != "branded":
            print(f"::error::{path.name}: installer proposes {value}, "
                  f"expected {proposed['variant']} or {proposed['variant']}-xxxx")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(check(sys.argv[1]))
