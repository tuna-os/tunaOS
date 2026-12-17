#!/usr/bin/env python3
"""Frontend pins and fishermand sources taken from a tuna-os/installer commit.

The medium installs each native frontend (kde, cosmic, niri, xfce) from the
Flatpak OCI image that `<desktop>/pin.env` names by digest, and builds
fishermand from `[installer_medium] fisherman_ref` in tunaos.toml. The
image-installer workflow can instead test the code of one tuna-os/installer
commit (`installer_ref`). This helper holds the logic of that path:

  row DESKTOP CHECKOUT
      The frontend's row of shared/ci/frontends.json in the checkout
      (app id, manifest, flatpak builder image), one `key=value` per line.
  override --pin PIN --checkout DIR --desktop D --oci DIR --arch A --out FILE
      Write a pin.env for a frontend that this job built from the checkout:
      the OCI digest of the local build, SOURCE_COMMIT = the checkout's
      commit, and the runtime of the manifest at that commit. A medium built
      with it is never published (image-installer.yml).
  fisherman CHECKOUT
      Print the git repository and the commit that fishermand comes from in
      that installer commit: the commit itself when fisherman's Go module is
      in the tree (fisherman/fisherman, after tuna-os/installer#495), else
      the commit of the `fisherman` gitlink in the repository .gitmodules
      names (tuna-os/fisherman).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

NATIVE = ("kde", "cosmic", "niri", "xfce")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
ARCHES = ("x86_64", "aarch64")
FLATHUB = "https://dl.flathub.org/repo/flathub.flatpakrepo"
# The OCI repository the override pin names. The image exists only in the
# job's OCI directory; no registry holds it, so the receipt says so.
LOCAL_REPO = "localhost/installer-ci-build"


class PinError(Exception):
    """The checkout, the build or the pin cannot give a valid override."""


def git(checkout: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(checkout), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def head_commit(checkout: Path) -> str:
    ref = git(checkout, "rev-parse", "HEAD")
    if not COMMIT.fullmatch(ref):
        raise PinError(f"{checkout}: HEAD is not a 40-hex commit: {ref!r}")
    return ref


# --- pin.env ------------------------------------------------------------------


def parse_pin(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep:
            raise PinError(f"pin: not a KEY=VALUE line: {line!r}")
        values.setdefault(key, value)
    return values


def replace_values(text: str, changes: dict[str, str]) -> str:
    """Replace the value of each KEY= line of text; append the keys it lacks."""
    out, seen = [], set()
    for line in text.splitlines():
        key = line.partition("=")[0]
        if line and not line.startswith("#") and key in changes and key not in seen:
            out.append(f"{key}={changes[key]}")
            seen.add(key)
        else:
            out.append(line)
    out.extend(f"{k}={v}" for k, v in changes.items() if k not in seen)
    return "\n".join(out) + "\n"


# --- the installer checkout ------------------------------------------------------


def frontend_row(checkout: Path, desktop: str) -> dict:
    if desktop not in NATIVE:
        raise PinError(f"{desktop}: not a native frontend ({' '.join(NATIVE)})")
    table = checkout / "shared/ci/frontends.json"
    if not table.is_file():
        raise PinError(f"{checkout}: no shared/ci/frontends.json; not a tuna-os/installer checkout")
    row = json.loads(table.read_text()).get(desktop)
    if not isinstance(row, dict):
        raise PinError(f"shared/ci/frontends.json has no row {desktop!r}")
    for key in ("app-id", "manifest-path", "flatpak-builder-image"):
        if not isinstance(row.get(key), str) or not row[key]:
            raise PinError(f"shared/ci/frontends.json {desktop}: no {key}")
    # The image tag and the manifest path go into a podman command line.
    if not re.fullmatch(r"[A-Za-z0-9._-]+", row["flatpak-builder-image"]):
        raise PinError(f"{desktop}: flatpak-builder-image is not a plain tag: {row['flatpak-builder-image']!r}")
    if not re.fullmatch(r"[A-Za-z0-9._/-]+\.(json|ya?ml)", row["manifest-path"]) or ".." in row["manifest-path"]:
        raise PinError(f"{desktop}: manifest-path is not a relative manifest path: {row['manifest-path']!r}")
    return row


def manifest_runtime(checkout: Path, row: dict) -> str:
    """NAME//BRANCH of the runtime the manifest builds against."""
    path = checkout / row["manifest-path"]
    if path.suffix != ".json":
        raise PinError(f"{path.name}: only JSON manifests are read")
    manifest = json.loads(path.read_text())
    name, branch = manifest.get("runtime"), manifest.get("runtime-version")
    if not name or not branch:
        raise PinError(f"{path.name}: no runtime or runtime-version")
    return f"{name}//{branch}"


def oci_digest(oci: Path) -> str:
    """The manifest digest of a single-image OCI layout (flatpak build-bundle --oci)."""
    index = json.loads((oci / "index.json").read_text())
    manifests = index.get("manifests") or []
    if len(manifests) != 1:
        raise PinError(f"{oci}: expected one manifest in index.json, found {len(manifests)}")
    digest = manifests[0].get("digest", "")
    if not DIGEST.fullmatch(digest):
        raise PinError(f"{oci}: manifest digest is not sha256:<64 hex>: {digest!r}")
    return digest


def fisherman_source(checkout: Path) -> tuple[str, str]:
    """(https repository, commit) that fishermand is built from at this commit."""
    ref = head_commit(checkout)
    # Read the tree, not the working directory: a checkout with submodules
    # has fisherman/fisherman/go.mod on disk in both layouts.
    parts = git(checkout, "ls-tree", "HEAD", "fisherman").split()
    if len(parts) >= 3 and parts[:2] == ["040000", "tree"]:
        if not git(checkout, "ls-tree", "HEAD", "fisherman/fisherman/go.mod"):
            raise PinError(f"{checkout}: fisherman/ holds no Go module at fisherman/fisherman")
        return https_repo(git(checkout, "remote", "get-url", "origin")), ref
    # "160000 commit <sha>\tfisherman": a gitlink (submodule).
    if len(parts) < 3 or parts[:2] != ["160000", "commit"]:
        raise PinError(f"{checkout}: fisherman is neither an in-tree Go module nor a gitlink")
    sub = parts[2]
    try:
        url = git(checkout, "config", "-f", ".gitmodules", "submodule.fisherman.url")
    except subprocess.CalledProcessError as err:
        raise PinError(f"{checkout}: .gitmodules names no url for fisherman") from err
    return https_repo(url), sub


def https_repo(url: str) -> str:
    """An https:// git URL for a remote, as build-fishermand.sh requires."""
    url = url.strip()
    match = re.fullmatch(r"git@github\.com:(.+)", url)
    if match:
        url = f"https://github.com/{match.group(1)}"
    if not url.startswith("https://"):
        raise PinError(f"not an https:// git URL: {url!r}")
    return url if url.endswith(".git") else f"{url}.git"


# --- flathub ------------------------------------------------------------------------


def remote_commit(ref: str, arch: str, kind: str = "runtime") -> str:
    """The current flathub commit of NAME//BRANCH for arch (flatpak remote-info)."""
    name, branch = ref.split("//", 1)
    out = subprocess.run(
        ["flatpak", "remote-info", "--user", "flathub", f"{kind}/{name}/{arch}/{branch}"],
        check=True, capture_output=True, text=True,
    ).stdout
    match = re.search(r"^\s*Commit:\s*([0-9a-f]{64})\s*$", out, re.M)
    if not match:
        raise PinError(f"flatpak remote-info {ref} ({arch}): no Commit line")
    return match.group(1)


def remote_metadata(ref: str, arch: str) -> str:
    name, branch = ref.split("//", 1)
    return subprocess.run(
        ["flatpak", "remote-info", "--user", "--show-metadata", "flathub", f"runtime/{name}/{arch}/{branch}"],
        check=True, capture_output=True, text=True,
    ).stdout


def gl_ref_from_metadata(metadata: str) -> str:
    """The Mesa extension ref a runtime's metadata asks for (its first GL version)."""
    section = re.search(r"^\[Extension org\.freedesktop\.Platform\.GL\]\n(.*?)(?=^\[|\Z)", metadata, re.M | re.S)
    if not section:
        raise PinError("runtime metadata has no org.freedesktop.Platform.GL extension point")
    versions = re.search(r"^versions\s*=\s*([^\n;]+)", section.group(1), re.M)
    version = re.search(r"^version\s*=\s*([^\n]+)", section.group(1), re.M)
    chosen = (versions or version)
    if not chosen:
        raise PinError("the GL extension point names no version")
    return f"org.freedesktop.Platform.GL.default//{chosen.group(1).strip()}"


# --- the override pin ---------------------------------------------------------------


def override_pin(
    pin_text: str,
    *,
    app_id: str,
    digest: str,
    source: str,
    arch: str,
    runtime: str,
    resolve=remote_commit,
    metadata=remote_metadata,
) -> str:
    """The pin.env of a frontend built in the job, derived from the desktop's pin."""
    if arch not in ARCHES:
        raise PinError(f"no frontend pin for arch {arch}")
    if not DIGEST.fullmatch(digest) or not COMMIT.fullmatch(source):
        raise PinError("override needs a sha256 digest and a 40-hex source commit")
    pin = parse_pin(pin_text)
    if pin.get("APP_ID") != app_id:
        raise PinError(f"frontends.json app id {app_id} != pin APP_ID {pin.get('APP_ID')}")
    changes = {
        "OCI_REPO": LOCAL_REPO,
        f"OCI_DIGEST_{arch}": digest,
        "SOURCE_COMMIT": source,
        # Every installer commit this path can build is past the daemon
        # client (#459, #461, #462 of 2026-11).
        "DAEMON_CLIENT_IN_DIGEST": "yes",
    }
    if pin.get("RUNTIME_REF") != runtime:
        changes["RUNTIME_REF"] = runtime
        changes[f"RUNTIME_COMMIT_{arch}"] = resolve(runtime, arch)
        if pin.get("GL_REF"):
            gl = gl_ref_from_metadata(metadata(runtime, arch))
            changes["GL_REF"] = gl
            changes[f"GL_COMMIT_{arch}"] = resolve(gl, arch)
    header = (
        f"# Override written by frontend_pin.py: {app_id} built in the image-installer\n"
        f"# job from tuna-os/installer {source} ({arch} only). No registry holds this\n"
        f"# image and a medium built with it is never published. The values of the\n"
        f"# other architecture are those of the base pin and are not used.\n"
    )
    return header + replace_values(pin_text, changes)


# --- CLI ------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_row = sub.add_parser("row")
    p_row.add_argument("desktop")
    p_row.add_argument("checkout", type=Path)
    p_over = sub.add_parser("override")
    p_over.add_argument("--pin", type=Path, required=True)
    p_over.add_argument("--checkout", type=Path, required=True)
    p_over.add_argument("--desktop", required=True)
    p_over.add_argument("--oci", type=Path, required=True)
    p_over.add_argument("--arch", required=True)
    p_over.add_argument("--out", type=Path, required=True)
    p_fish = sub.add_parser("fisherman")
    p_fish.add_argument("checkout", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "row":
            row = frontend_row(args.checkout, args.desktop)
            for key in ("app-id", "manifest-path", "flatpak-builder-image"):
                print(f"{key}={row[key]}")
        elif args.cmd == "override":
            row = frontend_row(args.checkout, args.desktop)
            text = override_pin(
                args.pin.read_text(),
                app_id=row["app-id"],
                digest=oci_digest(args.oci),
                source=head_commit(args.checkout),
                arch=args.arch,
                runtime=manifest_runtime(args.checkout, row),
            )
            args.out.write_text(text)
            print(f"frontend_pin: wrote {args.out}")
        else:
            repo, ref = fisherman_source(args.checkout)
            print(repo)
            print(ref)
    except (PinError, OSError, json.JSONDecodeError, subprocess.CalledProcessError) as err:
        print(f"frontend_pin: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
