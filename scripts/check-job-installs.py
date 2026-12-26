#!/usr/bin/env python3
"""List workflow jobs that break the install rule of tunaos-packages#1037 (#5909).

A job with a secret other than GITHUB_TOKEN, or any write permission, installs
only from a file with hashes (pip --require-hashes -r, npm ci). Every other job
pins an exact version. It reads pip and npm commands in `run:` blocks; installs
inside scripts that a job calls are not seen.

The exit status is 0 unless --strict is given; the Lint workflow gives it.
"""

import argparse
import re
import shlex
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SECRET = re.compile(r"secrets(?:\.(?!GITHUB_TOKEN\b)\w+|\[)")
INSTALL = re.compile(r"(?<![\w-])(pip3?|npm)\s+(install|i|add)(?![\w-])(.*)")
PIP_PIN = re.compile(r"^[\w.\[\],-]+==[^*]+$")
NPM_PIN = re.compile(r"^(@[\w.-]+/)?[\w.-]+@(\d+\.\d+\.\d+[\w.+-]*|\$\{?\w+\}?)$")


def privileged(workflow: dict, job: dict) -> bool:
    permissions = job.get("permissions", workflow.get("permissions"))
    if permissions == "write-all" or (isinstance(permissions, dict) and "write" in permissions.values()):
        return True
    return job.get("secrets") == "inherit" or bool(SECRET.search(str([workflow.get("env"), job])))


def commands(script: str):
    """Yield (tool, verb, arguments) for each install command in a run block."""
    for line in re.sub(r"\\\n", " ", script).splitlines():
        try:
            lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            tokens = list(lexer)
        except ValueError:
            tokens = line.split()
        # A quoted string stays one token, so `echo "pip install x"` is no command.
        words = [f"'{t}'" if " " in t else t for t in tokens]
        for part in re.split(r"\s(?:\|\||&&|;|\||\))(?=\s|$)", " ".join(words)):
            match = INSTALL.search(re.sub(r"'[^']*'", "''", part))
            if match:
                args = []
                for arg in match[3].split():
                    if arg[0] in "<>" or arg.isdigit():
                        break
                    args.append(arg)
                yield match[1], match[2], args


def pinned_file(path: Path) -> bool:
    if not path.is_file():
        return False
    for line in path.read_text().splitlines():
        line = line.split("#")[0].split(" --hash")[0].strip().rstrip("\\").strip()
        if line.startswith("-r "):
            if not pinned_file(path.parent / line[3:].strip()):
                return False
        elif line and not line.startswith("--") and not PIP_PIN.match(line.split(";")[0].strip()):
            return False
    return True


def violation(tool: str, args: list, needs_hashes: bool, root: Path) -> str:
    files, packages = [], []
    rest = iter(args)
    for arg in rest:
        if arg in ("-r", "--requirement"):
            files.append(next(rest, ""))
        elif not arg.startswith("-"):
            packages.append(arg)
    if needs_hashes:
        if tool != "npm" and "--require-hashes" in args and files and not packages:
            return ""
        return "privileged job: install from a hashed file (pip --require-hashes -r, npm ci)"
    pin = NPM_PIN if tool == "npm" else PIP_PIN
    if all(pin.match(p) for p in packages) and all(pinned_file(root / f) for f in files):
        return ""
    return "no exact version"


def check_workflow(path: Path, root: Path = ROOT) -> list:
    workflow = yaml.safe_load(path.read_text()) or {}
    found = []
    for name, job in (workflow.get("jobs") or {}).items():
        needs_hashes = privileged(workflow, job)
        for step in job.get("steps") or []:
            for tool, verb, args in commands(step.get("run", "")):
                reason = violation(tool, args, needs_hashes, root)
                if reason:
                    found.append(f"{path.name}: job {name}: `{tool} {verb} {' '.join(args)}`: {reason}")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--strict", action="store_true", help="exit 1 when a job breaks the rule")
    options = parser.parse_args()
    found = [f for p in sorted((ROOT / ".github/workflows").glob("*.y*ml")) for f in check_workflow(p)]
    print("\n".join(found))
    print(f"{len(found)} install(s) break the #1037 rule" + ("" if options.strict else " (report only)"))
    return 1 if options.strict and found else 0


if __name__ == "__main__":
    sys.exit(main())
