#!/usr/bin/env python3
"""Say whether a merge-queue entry changes an input of a heavy workflow.

`merge_group` has no `paths` filter, so merge-queue-builds.yml asks here. The
one list is the workflow's own `on.pull_request.paths`: no second copy to keep
in step. Changed paths come on stdin, one per line. Prints true or false.
"""

import re
import sys

import yaml


def pattern(glob):
    return re.compile(re.escape(glob).replace(r"\*\*", ".*").replace(r"\*", "[^/]*") + r"\Z")


def selected(globs, path):
    """GitHub's rule: patterns apply in order, `!` takes back what came before."""
    chosen = False
    for glob in globs:
        if pattern(glob.removeprefix("!")).match(path):
            chosen = not glob.startswith("!")
    return chosen


def main():
    with open(sys.argv[1], encoding="utf-8") as handle:
        workflow = yaml.safe_load(handle)
    # PyYAML resolves the bare key `on:` to the boolean True.
    globs = workflow.get("on", workflow.get(True))["pull_request"]["paths"]
    changed = [line for line in sys.stdin.read().splitlines() if line]
    print("true" if any(selected(globs, path) for path in changed) else "false")


if __name__ == "__main__":
    main()
