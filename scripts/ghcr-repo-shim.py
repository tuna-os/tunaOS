#!/usr/bin/env python3
"""Serve the tunaOS package repositories from GHCR over plain HTTP, locally.

repo.tunaos.org is gone (the R2 bucket and its DNS record were removed on
2026-12-19). Its Worker had already stopped reading R2: since 2026-12-12 every
path was served from a public GHCR artifact, ``tuna-os/tunaos-repo/*`` on ghcr.io
(tunaos-packages docs/R2-GHCR-MIGRATION.md, "Serve repo.tunaos.org from GHCR").
This script is that Worker, run next to the build instead of on Cloudflare.

Each artifact is an OCI index whose manifests carry one layer per file. The
layer's ``org.opencontainers.image.title`` annotation is the file's path under
the route prefix. ``ghcr-repo-routes.json`` maps prefixes to artifacts; it is
a copy of ``GHCR_ROUTES`` in tunaos-packages ``workers/wrangler.toml``. In
tunaos-packages, where there is no copy, the shim reads that file directly.

dnf, zypper, apt, pacman and portage keep talking HTTP to their usual paths,
and fetch only the files they need: the hummingbird family is ~32 GB, so
materializing whole repositories is not an option. Nothing here checks
package signatures. The package managers still do: gpgcheck=1, Signed-By,
SigLevel Required and verify-signature are unchanged.

``--pin-key`` names a committed key file. The shim then serves ``/public.gpg``
only when GHCR's bytes equal that file, so the key dnf and zypper import is
the one reviewed in git, not whatever the registry holds today.

Each artifact's tag is resolved to a digest on first use and held for the
life of the process, so one build reads one consistent snapshot of a
repository even if a publisher moves ``:current`` meanwhile.

``--local PREFIX=DIR`` (opt-in, off by default) serves every path under PREFIX
from DIR instead of GHCR, with no fallback. It exists to qualify a candidate
repository before anything consumes it (docs/HUMMINGBIRD-OCI-QUALIFICATION.md).
Nothing here verifies DIR; the caller does that before it starts the shim.

Usage: ghcr-repo-shim.py [--bind ADDR] [--port N] [--routes FILE] [--local PREFIX=DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REGISTRY = "https://ghcr.io"
# tunaOS keeps a JSON copy of the routes next to this file; tunaos-packages
# reads them from the Worker's own config.
ROUTES_FILE = next((p for p in (Path(__file__).with_name("ghcr-repo-routes.json"),
                                Path(__file__).resolve().parents[1] / "workers" / "wrangler.toml")
                    if p.exists()), Path(__file__).with_name("ghcr-repo-routes.json"))
INDEX_TYPES = (
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
)
MANIFEST_ACCEPT = ", ".join(INDEX_TYPES + (
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))
TITLE = "org.opencontainers.image.title"
ARCH_RE = re.compile(r"^(x86_64|x86_64_v[23]|aarch64|i686|ppc64le|s390x|armhfp)$")
REPO_PATH_RE = re.compile(r"^/repo/([^/]+)/([^/]+)/(.*)$")
ARTIFACT_RE = re.compile(r"^tuna-os/[a-z0-9._/-]+:[A-Za-z0-9._-]+$")
KEY_ALIASES = {"/keys/RPM-GPG-KEY-james-rc": "/public.gpg"}
CHUNK = 1 << 20
ATTEMPTS = 4


def log(msg: str) -> None:
    print(f"ghcr-repo-shim: {msg}", file=sys.stderr, flush=True)


def load_routes(path: Path) -> dict[str, str]:
    """Routes from a JSON object, or from GHCR_ROUTES in a wrangler.toml."""
    if path.suffix == ".toml":
        import tomllib  # Python 3.11+, only for the wrangler.toml form
        routes = json.loads(tomllib.loads(path.read_text())["vars"]["GHCR_ROUTES"])
    else:
        routes = json.loads(path.read_text())
    if not isinstance(routes, dict) or not routes:
        raise ValueError(f"{path}: expected a non-empty JSON object")
    for prefix, artifact in routes.items():
        if prefix.startswith("/") or not (prefix.endswith("/") or "/" not in prefix):
            raise ValueError(f"{path}: bad prefix {prefix!r}")
        if not ARTIFACT_RE.match(artifact):
            raise ValueError(f"{path}: bad artifact {artifact!r} for {prefix!r}")
    return routes


def parse_local(spec: str) -> tuple[str, Path]:
    """PREFIX=DIR -> (route prefix, resolved directory)."""
    prefix, _, directory = spec.partition("=")
    if not prefix.endswith("/") or prefix.startswith("/") or not directory:
        raise ValueError(f"bad local override {spec!r}: expected PREFIX/=DIR")
    if not Path(directory).is_dir():
        raise ValueError(f"local override {spec!r}: {directory} is not a directory")
    return prefix, Path(directory).resolve()


def transform_path(path: str) -> str:
    """repo-proxy.ts transformPath: /repo/fedora-40/x86_64/x -> /repo/fedora-40-x86_64/x."""
    m = REPO_PATH_RE.match(path)
    if m and ARCH_RE.match(m.group(2)):
        return f"/repo/{m.group(1)}-{m.group(2)}/{m.group(3)}"
    return path


def route(routes: dict[str, str], path: str) -> tuple[str, str] | None:
    """Return (artifact, file title) for a request path, or None (404)."""
    path = KEY_ALIASES.get(path, path)
    key = transform_path(path).lstrip("/")
    best = None
    for prefix, artifact in routes.items():
        is_file = not prefix.endswith("/")
        if (key == prefix) if is_file else key.startswith(prefix):
            if best is None or len(prefix) > len(best[0]):
                best = (prefix, artifact)
    if best is None:
        return None
    prefix, artifact = best
    title = key if not prefix.endswith("/") else key[len(prefix):]
    return (artifact, title) if title else None


class _NoAuthRedirect(urllib.request.HTTPRedirectHandler):
    """Follow GHCR's blob redirect to its CDN without the bearer token.

    The token is attached with add_unredirected_header, which urllib already
    drops on redirect; this class exists so that stays true if that changes.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.remove_header("Authorization")
        return new


OPENER = urllib.request.build_opener(_NoAuthRedirect)


class Artifact:
    def __init__(self, ref: str):
        self.name, self.tag = ref.rsplit(":", 1)
        self.lock = threading.Lock()
        self.token: str | None = None
        self.digest: str | None = None
        self.files: dict[str, tuple[str, int]] | None = None

    def _token(self, refresh: bool = False) -> str:
        if self.token is None or refresh:
            scope = urllib.parse.quote(f"repository:{self.name}:pull", safe=":/")
            with OPENER.open(f"{REGISTRY}/token?scope={scope}", timeout=60) as r:
                self.token = json.load(r)["token"]
        return self.token

    def open(self, path: str, accept: str | None = None, rng: str | None = None):
        last: Exception | None = None
        for attempt in range(ATTEMPTS):
            req = urllib.request.Request(f"{REGISTRY}/v2/{self.name}/{path}")
            req.add_unredirected_header("Authorization", f"Bearer {self._token(refresh=attempt > 0)}")
            if accept:
                req.add_header("Accept", accept)
            if rng:
                req.add_header("Range", rng)
            try:
                return OPENER.open(req, timeout=120)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    raise
                last = e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last = e
            time.sleep(2 ** attempt)
        raise RuntimeError(f"{self.name}/{path}: {last}")

    def _manifest(self, ref: str) -> tuple[dict, str]:
        with self.open(f"manifests/{ref}", accept=MANIFEST_ACCEPT) as r:
            return json.load(r), r.headers.get("Docker-Content-Digest", "")

    def index(self) -> dict[str, tuple[str, int]]:
        with self.lock:
            if self.files is None:
                top, digest = self._manifest(self.tag)
                children = [top]
                if top.get("mediaType") in INDEX_TYPES or "manifests" in top:
                    children = [self._manifest(m["digest"])[0] for m in top.get("manifests", [])]
                files: dict[str, tuple[str, int]] = {}
                for child in children:
                    for layer in child.get("layers", []):
                        title = layer.get("annotations", {}).get(TITLE)
                        if title:
                            files[title.lstrip("/")] = (layer["digest"], int(layer["size"]))
                self.files, self.digest = files, digest
                log(f"{self.name}:{self.tag} -> {digest or 'unknown digest'} ({len(files)} files)")
            return self.files


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    routes: dict[str, str] = {}
    pinned_key: bytes | None = None
    local: dict[str, Path] = {}
    artifacts: dict[str, Artifact] = {}
    artifacts_lock = threading.Lock()

    def log_message(self, fmt, *args):  # one line per request, on stderr
        log(fmt % args)

    def _artifact(self, ref: str) -> Artifact:
        with self.artifacts_lock:
            return self.artifacts.setdefault(ref, Artifact(ref))

    def _status(self, code: int, text: str) -> None:
        body = (text + "\n").encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        if path == "/healthz":
            return self._status(200, "ok")
        if ".." in path.split("/"):
            return self._status(400, "bad path")
        # apt asks a flat repository for `<uri>/./InRelease`. A WHATWG URL
        # parser (the old Worker) drops `.` segments; do the same.
        path = "/".join(seg for seg in path.split("/") if seg != ".")
        key = transform_path(path).lstrip("/")
        for prefix in sorted(self.local, key=len, reverse=True):
            if key.startswith(prefix):
                return self._serve_local(prefix, key[len(prefix):], path)
        hit = route(self.routes, path)
        if hit is None:
            return self._status(404, "no route")
        ref, title = hit
        art = self._artifact(ref)
        try:
            entry = art.index().get(title)
        except Exception as e:  # registry trouble is a 502, never a fallback
            log(f"index {ref}: {e}")
            return self._status(502, "registry error")
        if entry is None:
            return self._status(404, "not in artifact")
        digest, size = entry
        if self.pinned_key is not None and hit == (self.routes.get("public.gpg"), "public.gpg"):
            return self._serve_pinned_key(art, digest)
        if self.command == "HEAD":
            self.send_response(200)
            self.send_header("Content-Length", str(size))
            self.end_headers()
            return
        rng = self.headers.get("Range")
        try:
            upstream = art.open(f"blobs/{digest}", rng=rng)
        except Exception as e:
            log(f"blob {ref} {title}: {e}")
            return self._status(502, "registry error")
        with upstream:
            self.send_response(upstream.status)
            for h in ("Content-Length", "Content-Range", "Accept-Ranges"):
                if upstream.headers.get(h):
                    self.send_header(h, upstream.headers[h])
            if not upstream.headers.get("Content-Length"):
                # No length to frame the body: end it by closing.
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            while chunk := upstream.read(CHUNK):
                self.wfile.write(chunk)


    def _serve_local(self, prefix: str, name: str, path: str) -> None:
        """Serve DIR/name. A miss is a 404: never fall back to the registry."""
        directory = self.local[prefix]
        try:
            # resolve() follows symlinks, so a link that leaves DIR is refused too.
            file = (directory / name).resolve(strict=True)
            found = file.is_relative_to(directory) and file.is_file()
        except (OSError, ValueError):
            found = False
        log(f"local override {prefix}: {path} -> {200 if found else 404}")
        if not found:
            return self._status(404, "not in local override")
        with file.open("rb") as source:
            self.send_response(200)
            self.send_header("Content-Length", str(os.fstat(source.fileno()).st_size))
            self.end_headers()
            if self.command != "HEAD":
                while chunk := source.read(CHUNK):
                    self.wfile.write(chunk)

    def _serve_pinned_key(self, art: Artifact, digest: str) -> None:
        try:
            with art.open(f"blobs/{digest}") as r:
                body = r.read()
        except Exception as e:
            log(f"public.gpg: {e}")
            return self._status(502, "registry error")
        if body != self.pinned_key:
            log("public.gpg on GHCR differs from the pinned key; refusing to serve it")
            return self._status(502, "signing key mismatch")
        self.send_response(200)
        self.send_header("Content-Type", "application/pgp-keys")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def _exit_with_users(users: Path) -> None:
    """Stop once no build that registered in USERS is still running.

    Each build writes an empty file named after its PID before it checks
    /healthz, so a build that reuses this shim keeps it alive too.
    """
    while True:
        time.sleep(5)
        live = False
        for entry in users.iterdir():
            if entry.name.isdigit() and _alive(int(entry.name)):
                live = True
            else:
                # The users dir is sticky and shared: an unprivileged shim
                # cannot remove a PID file a root build left behind.
                try:
                    entry.unlink(missing_ok=True)
                except OSError:
                    pass
        if not live:
            log(f"no build registered in {users} is running; stopping")
            os._exit(0)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bind", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8735)
    ap.add_argument("--routes", type=Path, default=ROUTES_FILE)
    ap.add_argument("--users-dir", type=Path, metavar="DIR",
                    help="stop when no PID named by a file in DIR is running")
    ap.add_argument("--pin-key", type=Path, help="serve /public.gpg only if it equals this file")
    ap.add_argument("--local", action="append", default=[], metavar="PREFIX=DIR",
                    help="serve paths under PREFIX from DIR, with no registry fallback")
    args = ap.parse_args()
    Handler.local = dict(parse_local(spec) for spec in args.local)
    for prefix, directory in Handler.local.items():
        log(f"local override {prefix} -> {directory}")
    Handler.routes = load_routes(args.routes)
    if args.pin_key:
        Handler.pinned_key = args.pin_key.read_bytes()
    server = ThreadingHTTPServer((args.bind, args.port), Handler)
    server.daemon_threads = True
    if args.users_dir:
        threading.Thread(target=_exit_with_users, args=(args.users_dir,), daemon=True).start()
    log(f"serving {len(Handler.routes)} routes on http://{args.bind}:{args.port}/")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
