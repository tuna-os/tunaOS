#!/usr/bin/env python3
"""Read, look up and check the failure files in docs/ci-troubleshooting/failures/.

Each failure is one Markdown file with front matter, so two PRs that each add
a failure never edit the same lines (tunaOS#5968). The index is printed here
at read time. Never commit it: a committed index would move the conflict from
the table to the index.

    scripts/failure-catalog.py index [--area AREA]   list every failure
    scripts/failure-catalog.py row N                 file of the old table row N
    scripts/failure-catalog.py check                 validate every file

Front matter (``---`` lines at the top of the file, ``key: value``; a quoted
value is a JSON string):

    symptom     what someone would search for; must appear in the file
    area        one word: build, boot, installer, desktop, nvidia, ...
    fix_commit  optional: the commit that fixed it
    legacy_row  optional: the row number in the pre-split table (1-307)

To search the text: ``grep -rn "<symptom>" docs/ci-troubleshooting/``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAILURES = ROOT / "docs" / "ci-troubleshooting" / "failures"
REQUIRED = ("symptom", "area")
_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
_INDEX_NAME = re.compile(r"^index", re.I)


class Entry:
    """One failure file: its path, its front matter and whether it had any."""

    def __init__(self, path: Path, meta: dict[str, object], has_front_matter: bool) -> None:
        self.path = path
        self.meta = meta
        self.has_front_matter = has_front_matter


def _value(raw: str) -> object:
    raw = raw.strip()
    if raw.startswith('"'):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw
    if re.fullmatch(r"\d+", raw):
        return int(raw)
    return raw


def parse_front_matter(text: str) -> tuple[dict[str, object], bool]:
    match = _FRONT_MATTER.match(text)
    if not match:
        return {}, False
    meta: dict[str, object] = {}
    for line in match.group(1).splitlines():
        key, sep, raw = line.partition(":")
        if sep and key.strip():
            meta[key.strip()] = _value(raw)
    return meta, True


def load_entries(directory: Path = FAILURES) -> list[Entry]:
    entries = []
    for path in sorted(directory.glob("*.md")):
        meta, found = parse_front_matter(path.read_text(encoding="utf-8"))
        entries.append(Entry(path=path, meta=meta, has_front_matter=found))
    return entries


def problems(entries: list[Entry]) -> list[str]:
    found = []
    seen_rows: dict[int, str] = {}
    for entry in entries:
        name = entry.path.name
        if _INDEX_NAME.match(name):
            found.append(f"{name}: an index is generated, never committed (scripts/failure-catalog.py index)")
            continue
        if not entry.has_front_matter:
            found.append(f"{name}: no front matter")
            continue
        for key in REQUIRED:
            if not str(entry.meta.get(key, "")).strip():
                found.append(f"{name}: front matter lacks {key}")
        symptom = str(entry.meta.get("symptom", ""))
        if symptom and symptom not in entry.path.read_text(encoding="utf-8").split("\n---\n", 1)[-1]:
            found.append(f"{name}: the symptom is not in the file text, so grep cannot find it")
        row = entry.meta.get("legacy_row")
        if row is not None:
            if not isinstance(row, int):
                found.append(f"{name}: legacy_row is not a number")
            elif row in seen_rows:
                found.append(f"{name}: legacy_row {row} is also in {seen_rows[row]}")
            else:
                seen_rows[row] = name
    return found


def find_row(entries: list[Entry], number: int) -> Path | None:
    for entry in entries:
        if entry.meta.get("legacy_row") == number:
            return entry.path
    return None


def render_index(entries: list[Entry], area: str | None = None) -> str:
    lines = ["| File | Area | Row | Symptom |", "|---|---|---|---|"]
    for entry in entries:
        if area and entry.meta.get("area") != area:
            continue
        symptom = str(entry.meta.get("symptom", "")).replace("|", "\\|").replace("\n", " ")
        if len(symptom) > 140:
            symptom = symptom[:137].rstrip() + "..."
        row = entry.meta.get("legacy_row", "")
        lines.append(f"| {entry.path.name} | {entry.meta.get('area', '')} | {row} | {symptom} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--dir", type=Path, default=FAILURES, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True)
    index = sub.add_parser("index", help="print a table of every failure")
    index.add_argument("--area", help="list one area only")
    row = sub.add_parser("row", help="print the file of an old table row number")
    row.add_argument("number", type=int)
    sub.add_parser("check", help="validate every failure file")
    args = parser.parse_args(argv)

    entries = load_entries(args.dir)
    if args.command == "index":
        sys.stdout.write(render_index(entries, args.area))
        return 0
    if args.command == "row":
        path = find_row(entries, args.number)
        if path is None:
            print(f"no failure file has legacy_row {args.number}", file=sys.stderr)
            return 1
        print(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)
        return 0
    found = problems(entries)
    for line in found:
        print(line, file=sys.stderr)
    if not entries:
        print(f"no failure files in {args.dir}", file=sys.stderr)
        return 1
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
