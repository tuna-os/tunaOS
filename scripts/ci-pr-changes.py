#!/usr/bin/env python3
"""Decide whether a pull request touches a check's inputs.

Evaluates one entry of .github/pr-filters.yml against `git diff BASE...HEAD`
and prints `true` (run the check) or `false` (report success without running
it). The Pipelines-as-Code checks in .tekton/ call it after their clone; it is
the cluster-side replacement for pr.yml's dorny/paths-filter `changes` job.

Glob syntax follows that job (picomatch): `**` crosses `/`, `**/` also matches
no directory at all, `*` and `?` do not cross `/`, and a leading `!` negates.

- `filters` (any): relevant when one changed path matches one pattern.
- `every-filters` (every): relevant when one changed path matches every
  pattern, a `!` pattern matching when its glob does not.

Anything that cannot be decided -- no filter file, an unknown name, a failed
diff -- prints `true`: a check that runs needlessly costs minutes, a check that
is skipped wrongly ships an untested change.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def _matches(pattern: str, path: str) -> bool:
    if pattern.startswith("!"):
        return not glob_to_regex(pattern[1:]).match(path)
    return bool(glob_to_regex(pattern).match(path))


def relevant(patterns: list[str], paths: list[str], every: bool) -> bool:
    quantifier = all if every else any
    return any(quantifier(_matches(p, path) for p in patterns) for path in paths)


def load_filters(path: Path) -> dict[str, tuple[list[str], bool]]:
    import yaml

    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, tuple[list[str], bool]] = {}
    for key, every in (("filters", False), ("every-filters", True)):
        for name, patterns in (doc.get(key) or {}).items():
            out[name] = ([str(p) for p in patterns or []], every)
    return out


def changed_paths(base: str) -> list[str]:
    # --no-renames: a rename is its old path deleted and its new path added,
    # and both count, as they did in the paths-filter job.
    out = subprocess.check_output(
        ["git", "diff", "--no-renames", "--name-only", "-z", f"{base}...HEAD"]
    )
    return [p for p in out.decode("utf-8", "surrogateescape").split("\0") if p]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", help="filter name in the filter file")
    parser.add_argument("--base", required=True, help="base revision (merge base side)")
    parser.add_argument("--filters", default=".github/pr-filters.yml", type=Path)
    args = parser.parse_args(argv)

    try:
        filters = load_filters(args.filters)
        patterns, every = filters[args.name]
        if not patterns:
            raise KeyError(args.name)
        paths = changed_paths(args.base)
    except (OSError, KeyError, subprocess.CalledProcessError, ImportError) as exc:
        print(f"cannot decide ({exc!r}); running the check", file=sys.stderr)
        print("true")
        return 0
    decision = relevant(patterns, paths, every)
    print(f"{len(paths)} changed path(s); {args.name} relevant: {decision}", file=sys.stderr)
    print("true" if decision else "false")
    return 0


if __name__ == "__main__":
    sys.exit(main())
