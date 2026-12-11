#!/usr/bin/env python3
"""Assert a remote publishes every app the image declares from it.

`flatpak preinstall` runs on first boot, installs what the image declares, and
needs each ref on a configured remote. It skips a ref that no configured remote
carries, so an app declared with remote = "flatpark" (or "tuna-os") in
[flatpak_preinstall] (tunaos.toml) that the remote does not carry for an
architecture is left out of that architecture's first boot. Run this before
merging a declaration, against the live remote:

    check-flatpak-remote-apps.py                       # FlatPark
    check-flatpak-remote-apps.py --remote tuna-os      # a project's own OCI remote
    check-flatpak-remote-apps.py --index path/to/summary-or-index

FlatPark is an ostree repository: its `summary` file names every ref it
publishes (app/<id>/<arch>/<branch>) as a plain string. A tuna-os remote is an
OCI remote: each image in its `<remote>/index/static` labels its ref
`org.flatpak.ref`. Every declared app must have its ref for x86_64 and aarch64,
which are the architectures the images build for, unless --arch narrows it.

Exit 0 when every ref is published, 1 with one line per missing ref, 2 on bad
input.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
ARCHES = ("x86_64", "aarch64")
REMOTES = ("flatpark", "tuna-os")
REF_LABEL = "org.flatpak.ref"
SUMMARY_REF = re.compile(rb"app/[A-Za-z0-9._-]+/[A-Za-z0-9_]+/[A-Za-z0-9._-]+")


class InputError(ValueError):
    """The configuration or the remote cannot be read."""


def _module(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/lib/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def declared_refs(primary: dict, arches: tuple[str, ...] = ARCHES, remote: str = "flatpark") -> dict[str, str]:
    """Return {ref: where declared} for every app declared on the remote."""
    policy = _module("flatpak_preinstall")
    declarations = policy.validate(primary)
    scopes = [("common", declarations["common"])] + [
        (f"desktop_additions.{desktop}", apps) for desktop, apps in sorted(declarations["desktop_additions"].items())
    ]
    refs: dict[str, str] = {}
    for scope, apps in scopes:
        for app in apps:
            if app.get("remote", policy.DEFAULT_REMOTE) != remote:
                continue
            for arch in arches:
                refs.setdefault(f"app/{app['id']}/{arch}/{app['branch']}", scope)
    return refs


def published_refs(index: dict) -> set[str]:
    """Return the refs an OCI remote's index labels."""
    results = index.get("Results")
    if not isinstance(results, list):
        raise InputError("the index has no Results list")
    refs: set[str] = set()
    for repository in results:
        for image in repository.get("Images") or []:
            ref = (image.get("Labels") or {}).get(REF_LABEL)
            if isinstance(ref, str):
                refs.add(ref)
    return refs


def summary_refs(summary: bytes) -> set[str]:
    """Return the app refs an ostree summary names."""
    refs = {match.decode() for match in SUMMARY_REF.findall(summary)}
    if not refs:
        raise InputError("the summary names no app refs")
    return refs


def missing(primary: dict, published: set[str], arches: tuple[str, ...] = ARCHES, remote: str = "flatpark") -> list[str]:
    """Return one line per declared ref the remote does not publish."""
    return [
        f"not published on the {remote} remote: {ref} (declared in flatpak_preinstall.{scope})"
        for ref, scope in sorted(declared_refs(primary, arches, remote).items())
        if ref not in published
    ]


def source_url(primary: dict, remote: str) -> str:
    """The summary (FlatPark) or index (tuna-os) of the configured remote."""
    if remote == "flatpark":
        url = (primary.get("flatpak_remotes") or {}).get("flatpark", {}).get("url", "")
        if not url:
            raise InputError("[flatpak_remotes.flatpark] is missing; there is no remote to check")
        return url.rsplit("/", 1)[0] + "/summary"
    remote_url = primary["flatpak_preinstall"].get("remote_url", "")
    if not remote_url:
        raise InputError("flatpak_preinstall.remote_url is empty; there is no remote to check")
    return remote_url.rsplit("/", 1)[0] + "/index/static"


def read(source: str) -> bytes:
    try:
        if source.startswith("https://"):
            # tunaos.org's CDN refused urllib's default agent with a 403.
            request = urllib.request.Request(source, headers={"User-Agent": "tunaos-check-flatpak-remote-apps"})
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - https only
                return response.read()
        return Path(source).read_bytes()
    except (OSError, urllib.error.URLError) as err:
        raise InputError(f"cannot read {source}: {err}") from err


def published(remote: str, data: bytes) -> set[str]:
    if remote == "flatpark":
        return summary_refs(data)
    try:
        return published_refs(json.loads(data))
    except json.JSONDecodeError as err:
        raise InputError(f"the index is not JSON: {err}") from err


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root holding tunaos.toml")
    parser.add_argument("--remote", choices=REMOTES, default="flatpark", help="remote to check; default flatpark")
    parser.add_argument("--index", help="summary (flatpark) or index (tuna-os) URL (https) or file; default: the configured remote's")
    parser.add_argument("--arch", action="append", choices=ARCHES, help="architecture to require; default both")
    args = parser.parse_args(argv)
    try:
        primary = _module("tunaos_config").load(args.root / "tunaos.toml")
        arches = tuple(args.arch or ARCHES)
        source = args.index or source_url(primary, args.remote)
        problems = missing(primary, published(args.remote, read(source)), arches, args.remote)
    except (InputError, ValueError, KeyError) as err:
        print(f"check-flatpak-remote-apps: {err}", file=sys.stderr)
        return 2
    for line in problems:
        print(line, file=sys.stderr)
    if problems:
        return 1
    print(f"check-flatpak-remote-apps: {len(declared_refs(primary, arches, args.remote))} refs published ({source})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
