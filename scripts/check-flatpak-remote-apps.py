#!/usr/bin/env python3
"""Assert the tuna-os remote publishes every app the image declares from it.

`flatpak preinstall` runs on first boot, installs what the image declares, and
needs each ref on a configured remote. An app declared with remote = "tuna-os"
in [flatpak_preinstall] (tunaos.toml) that the remote does not carry for an
architecture makes that image's first boot fail to install it. Run this before
merging a declaration, against the live index:

    check-flatpak-remote-apps.py
    check-flatpak-remote-apps.py --index path/to/index-static.json

The index is the OCI index the remote serves (`<remote>/index/static`). Each
image in it labels its ref `org.flatpak.ref` (app/<id>/<arch>/<branch>); that
label, not the registry path, names what the remote publishes. Every declared
tuna-os app must have its ref for x86_64 and aarch64, which are the
architectures the images build for.

Exit 0 when every ref is published, 1 with one line per missing ref, 2 on bad
input.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
ARCHES = ("x86_64", "aarch64")
REF_LABEL = "org.flatpak.ref"


class InputError(ValueError):
    """The configuration or the index cannot be read."""


def _module(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/lib/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def declared_refs(primary: dict, arches: tuple[str, ...] = ARCHES) -> dict[str, str]:
    """Return {ref: where declared} for every app on the tuna-os remote."""
    policy = _module("flatpak_preinstall")
    declarations = policy.validate(primary)
    scopes = [("common", declarations["common"])] + [
        (f"desktop_additions.{desktop}", apps) for desktop, apps in sorted(declarations["desktop_additions"].items())
    ]
    refs: dict[str, str] = {}
    for scope, apps in scopes:
        for app in apps:
            if app.get("remote", policy.DEFAULT_REMOTE) != "tuna-os":
                continue
            for arch in arches:
                refs.setdefault(f"app/{app['id']}/{arch}/{app['branch']}", scope)
    return refs


def published_refs(index: dict) -> set[str]:
    """Return the refs the remote's OCI index labels."""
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


def missing(primary: dict, index: dict, arches: tuple[str, ...] = ARCHES) -> list[str]:
    """Return one line per declared ref the index does not publish."""
    published = published_refs(index)
    return [
        f"not published on the tuna-os remote: {ref} (declared in flatpak_preinstall.{scope})"
        for ref, scope in sorted(declared_refs(primary, arches).items())
        if ref not in published
    ]


def index_url(primary: dict) -> str:
    """The index of the remote that [flatpak_preinstall] remote_url names."""
    remote_url = primary["flatpak_preinstall"].get("remote_url", "")
    if not remote_url:
        raise InputError("flatpak_preinstall.remote_url is empty; there is no remote to check")
    return remote_url.rsplit("/", 1)[0] + "/index/static"


def read_index(source: str) -> dict:
    try:
        if source.startswith("https://"):
            # tunaos.org's CDN refuses urllib's default agent with a 403.
            request = urllib.request.Request(source, headers={"User-Agent": "tunaos-check-flatpak-remote-apps"})
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - https only
                return json.load(response)
        return json.loads(Path(source).read_text())
    except (OSError, urllib.error.URLError, json.JSONDecodeError) as err:
        raise InputError(f"cannot read the index {source}: {err}") from err


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root holding tunaos.toml")
    parser.add_argument("--index", help="index URL (https) or file; default: the remote_url's /index/static")
    parser.add_argument("--arch", action="append", choices=ARCHES, help="architecture to require; default both")
    args = parser.parse_args(argv)
    try:
        primary = _module("tunaos_config").load(args.root / "tunaos.toml")
        arches = tuple(args.arch or ARCHES)
        source = args.index or index_url(primary)
        problems = missing(primary, read_index(source), arches)
    except (InputError, ValueError, KeyError) as err:
        print(f"check-flatpak-remote-apps: {err}", file=sys.stderr)
        return 2
    for line in problems:
        print(line, file=sys.stderr)
    if problems:
        return 1
    print(f"check-flatpak-remote-apps: {len(declared_refs(primary, arches))} refs published ({source})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
