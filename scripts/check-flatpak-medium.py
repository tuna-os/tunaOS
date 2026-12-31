#!/usr/bin/env python3
"""Assert a live medium bakes exactly the declared Flatpak set (tunaOS#4907).

The declared set is build_scripts/desktop/flatpak-preinstall.tsv, which is
generated from [flatpak_preinstall] in tunaos.toml (scripts/lib/flatpak_preinstall.py).
The baked set is read from a preinstall.d directory, or from a list of app IDs.

    check-flatpak-medium.py --desktop gnome --preinstall-dir <root>/usr/share/flatpak/preinstall.d
    check-flatpak-medium.py --desktop kde --app io.github.kolunmi.Bazaar --app org.mozilla.firefox
    check-flatpak-medium.py --desktop gnome --store <root>/var/lib/flatpak
    check-flatpak-medium.py --desktop gnome --store <root>/var/lib/flatpak --absent org.tunaos.letters

    check-flatpak-medium.py --desktop tuna --store <root>/var/lib/flatpak --declared apps.txt

--declared replaces the generated policy for a cell with flatpak_set = "image":
the "ID BRANCH" lines that installer-medium/flatpak/image-set.py read from the
image's own preinstall.d (#6621).

--store reads what is deployed in a Flatpak installation directory
(`flatpak list --app` with FLATPAK_SYSTEM_DIR): the check of a baked medium
must use it, because --app only echoes a list the caller already holds.

--absent APP_ID (repeatable) removes a declared app from the expected set: an
arm64 medium leaves out the apps the remote publishes for no aarch64 build.

Exit 0 when equal. Exit 1 with a diff naming each missing, extra and
wrong-branch app. Exit 2 on bad input. Runtime sections (IsRuntime=true) are
not apps and are ignored: the medium bakes the runtimes the apps pull in.
"""

from __future__ import annotations

import argparse
import configparser
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POLICY = ROOT / "build_scripts/desktop/flatpak-preinstall.tsv"
SECTION_PREFIX = "Flatpak Preinstall "


class InputError(ValueError):
    """The policy or the baked set cannot be read."""


def expected_set(policy_path: Path, desktop: str) -> dict[str, str]:
    """Return {app id: branch} for a desktop: the '*' rows plus its own rows."""
    try:
        text = policy_path.read_text()
    except OSError as err:
        raise InputError(f"cannot read policy {policy_path}: {err}") from err
    apps: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 4:
            raise InputError(f"{policy_path}:{number}: expected scope, app ID, branch, remote")
        scope, app, branch, _remote = fields
        if scope in ("*", desktop):
            apps[app] = branch
    return apps


def declared_set(path: Path) -> dict[str, str]:
    """Return {app id: branch} from image-set.py's "ID BRANCH" lines."""
    try:
        apps = dict(line.split() for line in path.read_text().splitlines() if line.strip())
    except (OSError, ValueError) as err:
        raise InputError(f"cannot read the declared set {path}: {err}") from err
    if not apps:
        raise InputError(f"the declared set {path} is empty")
    return apps


def baked_from_dir(directory: Path) -> dict[str, str]:
    """Return {app id: branch} from every *.preinstall file in a directory."""
    if not directory.is_dir():
        raise InputError(f"not a directory: {directory}")
    apps: dict[str, str] = {}
    for path in sorted(directory.glob("*.preinstall")):
        parser = configparser.RawConfigParser(strict=False)
        parser.optionxform = str
        try:
            parser.read_string(path.read_text())
        except (OSError, configparser.Error) as err:
            raise InputError(f"cannot parse {path}: {err}") from err
        for section in parser.sections():
            if not section.startswith(SECTION_PREFIX):
                continue
            if parser.get(section, "IsRuntime", fallback="false").strip().lower() == "true":
                continue
            apps[section[len(SECTION_PREFIX):].strip()] = parser.get(section, "Branch", fallback="stable").strip()
    return apps


def parse_flatpak_list(text: str) -> dict[str, str]:
    """Parse `flatpak list --app --columns=application,branch` output."""
    apps: dict[str, str] = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) >= 2:
            apps[fields[0]] = fields[1]
        elif fields:
            raise InputError(f"unexpected flatpak list line: {line!r}")
    return apps


def baked_from_store(store: Path) -> dict[str, str]:
    """Return {app id: branch} deployed in a Flatpak installation directory."""
    if not store.is_dir():
        raise InputError(f"not a directory: {store}")
    env = {**os.environ, "FLATPAK_SYSTEM_DIR": str(store)}
    try:
        done = subprocess.run(
            ["flatpak", "list", "--system", "--app", "--columns=application,branch"],
            env=env, capture_output=True, text=True, check=True,
        )
    except (OSError, subprocess.CalledProcessError) as err:
        raise InputError(f"cannot list the store {store}: {err}") from err
    return parse_flatpak_list(done.stdout)


def baked_from_ids(ids: list[str]) -> dict[str, str]:
    """Return {app id: branch} from IDs; `id//branch` names a branch, else stable."""
    apps: dict[str, str] = {}
    for item in ids:
        app, _, branch = item.partition("//")
        apps[app] = branch or "stable"
    return apps


def diff(expected: dict[str, str], baked: dict[str, str], source: str = "tunaos.toml") -> list[str]:
    """Return one line per difference; empty means the sets are equal."""
    lines = [f"missing from the medium: {app} ({expected[app]})" for app in sorted(expected.keys() - baked.keys())]
    lines += [f"not declared in {source}: {app} ({baked[app]})" for app in sorted(baked.keys() - expected.keys())]
    lines += [
        f"wrong branch: {app} declared {expected[app]}, baked {baked[app]}"
        for app in sorted(expected.keys() & baked.keys())
        if expected[app] != baked[app]
    ]
    return lines


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--desktop", required=True, help="logical desktop id, such as gnome or kde")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--preinstall-dir", type=Path, help="the medium's flatpak preinstall.d directory")
    source.add_argument("--store", type=Path, help="a Flatpak installation directory (FLATPAK_SYSTEM_DIR), such as <root>/var/lib/flatpak")
    source.add_argument("--app", action="append", help="a baked app ID (repeatable)")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY, help="the generated flatpak-preinstall.tsv")
    parser.add_argument("--declared", type=Path,
                        help="the image's own set (image-set.py --apps-out), instead of --policy")
    # The native installer frontend is a Flatpak in the same store, pinned by
    # installer-medium/frontends/<desktop>/pin.env, not by tunaos.toml.
    # An arm64 medium leaves out the apps its remote publishes for no aarch64
    # build (bake-flatpaks.sh); each one is named here and only that one is excused.
    parser.add_argument("--absent", action="append", default=[], metavar="APP_ID",
                        help="a declared app the medium leaves out on purpose (repeatable)")
    parser.add_argument("--installer", help="the cell's installer app ID; left out of the comparison")
    args = parser.parse_args(argv)
    try:
        expected = declared_set(args.declared) if args.declared else expected_set(args.policy, args.desktop)
        if args.store:
            baked = baked_from_store(args.store)
        elif args.preinstall_dir:
            baked = baked_from_dir(args.preinstall_dir)
        else:
            baked = baked_from_ids(args.app)
    except InputError as err:
        print(f"check-flatpak-medium: {err}", file=sys.stderr)
        return 2
    for app in args.absent:
        expected.pop(app, None)
    if args.installer:
        baked.pop(args.installer, None)
    source = "the image" if args.declared else "tunaos.toml"
    problems = diff(expected, baked, source)
    if problems:
        print(f"check-flatpak-medium: the {args.desktop} medium differs from {source if args.declared else args.policy.name}:", file=sys.stderr)
        for line in problems:
            print(f"  {line}", file=sys.stderr)
        return 1
    print(f"check-flatpak-medium: {args.desktop} medium matches ({len(expected)} apps)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
