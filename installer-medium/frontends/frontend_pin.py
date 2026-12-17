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
  bump [--write] [--report FILE]
      Move the four pin.env files and fisherman_ref to what tuna-os/installer
      ships, but only to a commit its promote gate moved to `prod` (every
      check green, promote.yml there). installer-frontend-pins.yml runs it
      daily and opens the pull request.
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


# --- bump: follow what tuna-os/installer promotes ------------------------------------

INSTALLER = "tuna-os/installer"
SOCKET = "/run/fisherman/io.tunaos.Fisherman"
SUBJECT = re.compile(r"^Built from ([0-9a-f]{40})$")
FISHERMAN_LINE = re.compile(r'^fisherman_ref = "([0-9a-f]{40})"$', re.M)


def gh_api(path: str) -> object:
    out = subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def inspect_tag(image: str) -> tuple[str, dict]:
    """(manifest digest, labels) of a registry tag. flatpak build-bundle --oci
    writes the commit subject, the ref and the app metadata as labels."""
    out = subprocess.run(["skopeo", "inspect", f"docker://{image}"], check=True, capture_output=True, text=True).stdout
    data = json.loads(out)
    return data["Digest"], data.get("Labels") or {}


def bundle_runtime(labels: dict) -> str:
    """NAME//BRANCH from the `runtime=NAME/ARCH/BRANCH` line of the app metadata."""
    match = re.search(r"^runtime=([^/\n]+)/[^/\n]+/([^/\n]+)$", labels.get("org.flatpak.metadata", ""), re.M)
    if not match:
        raise PinError("the bundle metadata names no runtime")
    return f"{match.group(1)}//{match.group(2)}"


def compare(base: str, head: str) -> str:
    """GitHub's compare status of head against base: ahead, behind, identical or diverged."""
    return gh_api(f"repos/{INSTALLER}/compare/{base}...{head}")["status"]


def path_type(ref: str, path: str) -> str:
    """dir, file or submodule: what `path` is in the installer tree at ref."""
    data = gh_api(f"repos/{INSTALLER}/contents/{path}?ref={ref}")
    return "dir" if isinstance(data, list) else data.get("type", "")


def last_commit(ref: str, path: str) -> str:
    return gh_api(f"repos/{INSTALLER}/commits?sha={ref}&path={path}&per_page=1")[0]["sha"]


def holds_client(image: str) -> bool:
    """True when the bundle holds the daemon socket path (frontends/README.md).

    The KDE binary stores it as UTF-16 (QStringLiteral), so both encodings
    are searched, in every file of every layer."""
    import tarfile
    import tempfile

    needles = (SOCKET.encode(), SOCKET.encode("utf-16-le"))
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["skopeo", "copy", "--quiet", f"docker://{image}", f"dir:{tmp}"], check=True)
        manifest = json.loads((Path(tmp) / "manifest.json").read_text())
        for layer in manifest.get("layers", []):
            with tarfile.open(Path(tmp) / layer["digest"].split(":", 1)[1], mode="r:*") as tar:
                for member in tar:
                    if not member.isfile():
                        continue
                    data = tar.extractfile(member).read()
                    if any(n in data for n in needles):
                        return True
    return False


def render_pin(desktop: str, v: dict[str, str], *, date: str) -> str:
    lines = [
        f"# Pinned frontend artifact for {v['APP_ID']}. Every value is immutable: an OCI manifest",
        "# digest, a git commit or an ostree commit. A tag or branch here fails",
        "# install.sh --check-pin and the bats pin test. Bump with the whole set.",
        "#",
        f"# Written by frontend_pin.py bump on {date}. The image is the Flatpak OCI",
        f"# bundle that tuna-os/installer's publish-oci.yml pushes to {v['OCI_REPO']}:{desktop}-<arch>.",
        "# Both digests carry the label org.flatpak.subject 'Built from SOURCE_COMMIT',",
        "# a commit that the installer's promote gate moved to prod (every check green).",
        f"APP_ID={v['APP_ID']}",
        f"OCI_REPO={v['OCI_REPO']}",
        f"OCI_DIGEST_x86_64={v['OCI_DIGEST_x86_64']}",
        f"OCI_DIGEST_aarch64={v['OCI_DIGEST_aarch64']}",
        "# yes when both bundles hold the daemon socket path /run/fisherman/io.tunaos.Fisherman.",
        f"SOURCE_COMMIT={v['SOURCE_COMMIT']}",
        f"DAEMON_CLIENT_IN_DIGEST={v['DAEMON_CLIENT_IN_DIGEST']}",
        "# The runtime of the manifest at SOURCE_COMMIT, from flathub, pinned to an ostree commit.",
        f"RUNTIME_REF={v['RUNTIME_REF']}",
        f"RUNTIME_COMMIT_x86_64={v['RUNTIME_COMMIT_x86_64']}",
        f"RUNTIME_COMMIT_aarch64={v['RUNTIME_COMMIT_aarch64']}",
    ]
    if v.get("GL_REF"):
        lines += [
            "# Mesa for the runtime (its GL extension point), flathub.",
            f"GL_REF={v['GL_REF']}",
            f"GL_COMMIT_x86_64={v['GL_COMMIT_x86_64']}",
            f"GL_COMMIT_aarch64={v['GL_COMMIT_aarch64']}",
        ]
    return "\n".join(lines) + "\n"


class Sources:
    """The outside world of a bump; tests replace each callable."""

    inspect = staticmethod(inspect_tag)
    compare = staticmethod(compare)
    path_type = staticmethod(path_type)
    last_commit = staticmethod(last_commit)
    holds_client = staticmethod(holds_client)
    resolve = staticmethod(remote_commit)
    metadata = staticmethod(remote_metadata)


def bump_frontend(desktop: str, pin_text: str, src=Sources, *, date: str) -> tuple[str | None, str]:
    """(new pin.env text or None, one report line) for one desktop."""
    pin = parse_pin(pin_text)
    repo = pin["OCI_REPO"]
    found = {arch: src.inspect(f"{repo}:{desktop}-{arch}") for arch in ARCHES}
    matches = [SUBJECT.match(labels.get("org.flatpak.subject", "")) for _, labels in found.values()]
    shas = {m.group(1) if m else None for m in matches}
    if len(shas) != 1 or None in shas:
        return None, f"{desktop}: kept; the two tags were not built from one commit ({sorted(map(str, shas))})"
    sha = shas.pop()
    digests = {arch: found[arch][0] for arch in ARCHES}
    if sha == pin["SOURCE_COMMIT"] and all(digests[a] == pin[f"OCI_DIGEST_{a}"] for a in ARCHES):
        return None, f"{desktop}: up to date at {sha[:8]}"
    if src.compare("prod", sha) not in ("identical", "behind"):
        return None, f"{desktop}: kept; {sha[:8]} is not on installer prod (not promoted, so not all checks green)"
    if src.compare(pin["SOURCE_COMMIT"], sha) not in ("identical", "ahead"):
        return None, f"{desktop}: kept; {sha[:8]} does not descend from the pinned {pin['SOURCE_COMMIT'][:8]}"
    for arch in ARCHES:
        if not DIGEST.fullmatch(digests[arch]):
            raise PinError(f"{desktop}-{arch}: registry digest {digests[arch]!r}")
    for arch in ARCHES:
        ref = found[arch][1].get("org.flatpak.ref", "")
        if ref != f"app/{pin['APP_ID']}/{arch}/master":
            raise PinError(f"{desktop}-{arch}: the bundle is {ref!r}, not {pin['APP_ID']}; a person must review that")
    runtimes = {bundle_runtime(found[arch][1]) for arch in ARCHES}
    if len(runtimes) != 1:
        return None, f"{desktop}: kept; the two bundles name different runtimes {sorted(runtimes)}"
    runtime = runtimes.pop()
    new = dict(pin)
    new.update({f"OCI_DIGEST_{a}": digests[a] for a in ARCHES})
    new["SOURCE_COMMIT"] = sha
    client = all(src.holds_client(f"{repo}@{digests[a]}") for a in ARCHES)
    new["DAEMON_CLIENT_IN_DIGEST"] = "yes" if client else "no"
    note = ""
    if runtime != pin["RUNTIME_REF"]:
        new["RUNTIME_REF"] = runtime
        for arch in ARCHES:
            new[f"RUNTIME_COMMIT_{arch}"] = src.resolve(runtime, arch)
        if pin.get("GL_REF"):
            new["GL_REF"] = gl_ref_from_metadata(src.metadata(runtime, "x86_64"))
            for arch in ARCHES:
                new[f"GL_COMMIT_{arch}"] = src.resolve(new["GL_REF"], arch)
        note = f", runtime {pin['RUNTIME_REF']} -> {runtime}"
    if not client:
        note += ", DAEMON CLIENT NOT FOUND"
    line = f"{desktop}: {pin['SOURCE_COMMIT'][:8]} -> {sha[:8]}{note}"
    return render_pin(desktop, new, date=date), line


def bump_fisherman(toml_text: str, src=Sources) -> tuple[str | None, str]:
    match = FISHERMAN_LINE.search(toml_text)
    if not match:
        raise PinError('tunaos.toml: no fisherman_ref = "<40 hex>" line')
    pin = match.group(1)
    kind = src.path_type("prod", "fisherman")
    if kind != "dir":
        return None, (f"fisherman_ref: kept at {pin[:8]}; installer prod carries fisherman as a "
                      f"{kind or 'missing path'}, not the in-tree module (tuna-os/installer#495)")
    head = src.last_commit("prod", "fisherman")
    if head == pin:
        return None, f"fisherman_ref: up to date at {pin[:8]}"
    if src.compare(pin, head) not in ("identical", "ahead"):
        return None, (f"fisherman_ref: kept at {pin[:8]}; the newest fisherman/ commit on prod "
                      f"({head[:8]}) does not contain it (its branch is not merged)")
    return FISHERMAN_LINE.sub(f'fisherman_ref = "{head}"', toml_text, count=1), f"fisherman_ref: {pin[:8]} -> {head[:8]}"


def bump(frontends: Path, toml: Path, *, write: bool, src=Sources, date: str) -> list[str]:
    report = []
    for desktop in NATIVE:
        path = frontends / desktop / "pin.env"
        text, line = bump_frontend(desktop, path.read_text(), src, date=date)
        report.append(line)
        if text and write:
            path.write_text(text)
    text, line = bump_fisherman(toml.read_text(), src)
    report.append(line)
    if text and write:
        toml.write_text(text)
    return report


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
    p_bump = sub.add_parser("bump")
    p_bump.add_argument("--write", action="store_true")
    p_bump.add_argument("--report", type=Path)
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
        elif args.cmd == "fisherman":
            repo, ref = fisherman_source(args.checkout)
            print(repo)
            print(ref)
        else:
            import datetime

            here = Path(__file__).resolve().parent
            report = bump(here, here.parents[1] / "tunaos.toml", write=args.write,
                          date=datetime.date.today().isoformat())
            text = "\n".join(f"- {line}" for line in report) + "\n"
            print(text, end="")
            if args.report:
                args.report.write_text(text)
    except (PinError, OSError, json.JSONDecodeError, subprocess.CalledProcessError) as err:
        print(f"frontend_pin: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
