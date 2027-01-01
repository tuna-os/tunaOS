#!/usr/bin/env python3
"""Can everything in a session snap find its libraries?

Some packages keep a private library outside the normal directory and point a
RUNPATH at the absolute path, such as /usr/lib/<triplet>/pulseaudio. Inside a
snap that path does not exist, so the program stops in the loader. niri drops
the output of the programs it starts, so its bar was missing with nothing in
any log (run 53095169865, #5652), and snapcraft's library linter says nothing.

Usage: snap_libs.py PRIME_DIR

It looks up what each program and library of the snap needs in the snap's own
LD_LIBRARY_PATH and RUNPATHs, and names each library that the snap carries only
where the loader does not look. One that the snap does not carry at all comes
from the base.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import yaml

ENTRY = re.compile(r"\((NEEDED|RUNPATH|RPATH)\)[^\[]*\[([^\]]*)\]")


def is_elf(path: Path) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as f:
        return f.read(4) == b"\x7fELF"


def dynamic(path: Path) -> tuple[list[str], list[str]]:
    """The NEEDED names and the RUNPATH entries."""
    text = subprocess.run(["readelf", "-dW", str(path)], capture_output=True, text=True, check=True).stdout
    needed, runpath = [], []
    for tag, value in ENTRY.findall(text):
        if tag == "NEEDED":
            needed.append(value)
        else:
            runpath += value.split(":")
    return needed, runpath


def inside(root: Path, entry: str, layout: dict) -> Path | None:
    """The directory of the snap that a search path entry names, if any."""
    if entry.startswith("$SNAP/"):
        return root / entry[len("$SNAP/"):]
    for target, source in layout.items():
        bind = source.get("bind") or source.get("symlink") or ""
        if bind.startswith("$SNAP/") and (entry == target or entry.startswith(target + "/")):
            return root / bind[len("$SNAP/"):] / entry[len(target):].lstrip("/")
    return None


def check(root: Path) -> list[str]:
    meta = yaml.safe_load((root / "meta/snap.yaml").read_text())
    layout = meta.get("layout") or {}
    search = [d for e in meta["environment"]["LD_LIBRARY_PATH"].split(":") if (d := inside(root, e, layout))]
    carried: dict[str, list[Path]] = {}
    for path in root.rglob("*.so*"):
        carried.setdefault(path.name, []).append(path)

    problems: dict[str, str] = {}
    for path in sorted(p for p in root.rglob("*") if is_elf(p)):
        needed, runpath = dynamic(path)
        own = [Path(e.replace("${ORIGIN}", "$ORIGIN").replace("$ORIGIN", str(path.parent))) if "ORIGIN" in e
               else inside(root, e, layout) for e in runpath]
        for name in needed:
            if name not in carried or any(d and (d / name).exists() for d in [*search, *own]):
                continue
            # A plugin directory: the program that loads it loads the siblings
            # too, as NetworkManager does with libnm-wwan.so (run 53105755943).
            if (path.parent / name).exists():
                continue
            where = carried[name][0].parent.relative_to(root)
            problems.setdefault(name, f"{path.relative_to(root)} needs {name}, which is only in {where}: add it to LD_LIBRARY_PATH")
    return list(problems.values())


def main(argv: list[str]) -> int:
    problems = check(Path(argv[0]).resolve())
    for problem in problems:
        print(f"::error::{problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
