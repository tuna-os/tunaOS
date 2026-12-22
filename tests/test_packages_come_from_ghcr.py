"""Image builds read the tunaOS package repositories from GHCR (ADR 0019).

repo.tunaos.org is gone. scripts/ghcr-repo-shim.py serves its paths from
ghcr.io/tuna-os/tunaos-repo/* on the build host, and
build_scripts/lib/tunaos-repo.sh points repo files at that shim for the
build and back at the canonical URL in Containerfile.final.
"""
from __future__ import annotations

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "build_scripts" / "lib" / "tunaos-repo.sh"
CANONICAL = "https://repo.tunaos.org/"
BUILD = "http://tunaos-repo.internal:8735/"

_spec = importlib.util.spec_from_file_location("ghcr_repo_shim", ROOT / "scripts" / "ghcr-repo-shim.py")
shim = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shim)
ROUTES = shim.load_routes(ROOT / "scripts" / "ghcr-repo-routes.json")


def _build_urls() -> set[str]:
    """Every repo.tunaos.org URL a build reads (the r2-dependency-report scan)."""
    files = [ROOT / "tunaos.toml", *ROOT.glob("Containerfile*"), *(ROOT / "build_scripts").rglob("*.sh")]
    urls = set()
    for f in files:
        for line in f.read_text(errors="replace").splitlines():
            if line.lstrip().startswith("#"):
                continue
            urls.update(re.findall(r"https://repo\.tunaos\.org/[^\s\"'\\)]*", line))
    return {u for u in urls if u != CANONICAL}


@pytest.mark.parametrize("url", sorted(_build_urls()))
def test_every_repository_a_build_reads_has_a_ghcr_route(url):
    path = "/" + url[len(CANONICAL):]
    arches = ["x86_64", "aarch64"] if re.search(r"\$(basearch|arch)", path) else [None]
    for arch in arches:
        p = re.sub(r"\$(basearch|arch)", arch, path) if arch else path
        probe = p if not p.endswith("/") and "." in p.rsplit("/", 1)[-1] else p.rstrip("/") + "/repodata/repomd.xml"
        hit = shim.route(ROUTES, probe)
        if hit is None and arch == "aarch64":
            continue  # some families publish x86_64 only; the build gates arm64 cells
        assert hit is not None, f"{url} ({probe}) has no route in scripts/ghcr-repo-routes.json"
        artifact, title = hit
        assert artifact.startswith("tuna-os/tunaos-repo/")
        assert title


def test_route_matches_the_worker():
    assert shim.route(ROUTES, "/public.gpg") == ("tuna-os/tunaos-repo/root:current", "public.gpg")
    assert shim.route(ROUTES, "/keys/RPM-GPG-KEY-james-rc") == ("tuna-os/tunaos-repo/root:current", "public.gpg")
    assert shim.route(ROUTES, "/hummingbird/20251124-x86_64/repodata/repomd.xml") == (
        "tuna-os/tunaos-repo/hummingbird-20251124-x86_64:current", "repodata/repomd.xml")
    # repo-proxy.ts transformPath: /repo/<rel>/<arch>/ is /repo/<rel>-<arch>/.
    assert shim.route(ROUTES, "/repo/10/x86_64/repodata/repomd.xml") == (
        "tuna-os/tunaos-repo/repo-10-x86_64:current", "repodata/repomd.xml")
    assert shim.route(ROUTES, "/repo/10-stream-x86_64/a.rpm")[1] == "a.rpm"
    assert shim.route(ROUTES, "/nothing/here") is None
    assert shim.route(ROUTES, "/hummingbird/20251124-x86_64/") is None


def test_routes_name_only_tuna_os_artifacts(tmp_path):
    bad = tmp_path / "routes.json"
    bad.write_text('{"x/": "evil/thing:latest"}')
    with pytest.raises(ValueError):
        shim.load_routes(bad)


def _bash(script: str, present: str = "1") -> str:
    return subprocess.run(["bash", "-c", f"set -euo pipefail; TUNAOS_REPO_SHIM_PRESENT={present}; source {LIB}; {script}"],
                          check=True, capture_output=True, text=True).stdout


def test_writers_map_canonical_urls_to_the_build_shim():
    assert _bash("tunaos_repo_url https://repo.tunaos.org/public.gpg") == BUILD + "public.gpg\n"
    assert _bash("tunaos_repo_url file:///run/utah-packages") == "file:///run/utah-packages\n"
    assert _bash("printf 'baseurl=https://repo.tunaos.org/x/\\n' | tunaos_repo_filter") == f"baseurl={BUILD}x/\n"


def test_published_images_keep_the_canonical_urls(tmp_path):
    repos = tmp_path / "etc" / "yum.repos.d"
    repos.mkdir(parents=True)
    shipped = "[t]\nbaseurl=https://repo.tunaos.org/hummingbird/20251124-$basearch/\ngpgcheck=1\ngpgkey=https://repo.tunaos.org/public.gpg\n"
    (repos / "t.repo").write_text(shipped)
    _bash(f"tunaos_repo_activate {tmp_path}")
    assert (repos / "t.repo").read_text() == shipped.replace(CANONICAL, BUILD)
    subprocess.run(["bash", str(LIB), "restore", str(tmp_path)], check=True, capture_output=True)
    assert (repos / "t.repo").read_text() == shipped


def test_the_build_starts_the_shim_and_the_final_stage_restores():
    inner = (ROOT / "scripts" / "build-image-inner.sh").read_text()
    assert "scripts/ghcr-repo-shim.py" in inner
    assert "--pin-key experiences/tuna/tideforge-public.gpg" in inner
    assert '"--add-host" "tunaos-repo.internal:' in inner
    final = (ROOT / "Containerfile.final").read_text()
    assert "tunaos-repo.sh restore /" in final
    assert "--users-dir" in inner


def test_builds_without_the_shim_keep_the_canonical_urls(tmp_path):
    """The custom overlay and plain podman builds source lib.sh too; with no
    shim they must not write or activate the build-only host."""
    assert _bash("tunaos_repo_url https://repo.tunaos.org/public.gpg", present="0") == CANONICAL + "public.gpg\n"
    assert _bash("printf 'x=https://repo.tunaos.org/a/\\n' | tunaos_repo_filter", present="0") == f"x={CANONICAL}a/\n"
    repos = tmp_path / "etc" / "yum.repos.d"
    repos.mkdir(parents=True)
    (repos / "t.repo").write_text(f"baseurl={CANONICAL}x/\n")
    _bash(f"tunaos_repo_activate {tmp_path}", present="0")
    assert (repos / "t.repo").read_text() == f"baseurl={CANONICAL}x/\n"


def test_the_pinned_key_is_the_committed_tuna_os_key():
    key = (ROOT / "experiences" / "tuna" / "tideforge-public.gpg").read_bytes()
    assert key.startswith(b"-----BEGIN PGP PUBLIC KEY BLOCK-----")


def test_apt_flat_repository_paths_resolve():
    """apt asks a flat repository for `<uri>/./InRelease` (run 50591241293)."""
    import inspect
    src = inspect.getsource(shim.Handler.do_GET)
    assert 'if seg != "."' in src
    path = "/".join(seg for seg in "/tideforge/debian-sid/./InRelease".split("/") if seg != ".")
    assert shim.route(ROUTES, path) == ("tuna-os/tunaos-repo/tideforge-debian-sid:current", "InRelease")
