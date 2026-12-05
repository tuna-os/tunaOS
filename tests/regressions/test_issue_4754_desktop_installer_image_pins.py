"""tunaOS#4754: the KDE, Niri, COSMIC and XFCE live media installed an
installer Flatpak from the unsigned tuna-os remote with no reviewed pin.

The media now build the installer in from its OCI image, fetched from the
registry by the reviewed manifest digest; no Flatpak remote is used.

Falsification: these tests fail when a desktop's installer app is mapped in
customize-live.sh without a digest pin for both architectures, when the
fetcher accepts a manifest or blob whose bytes do not hash to their digest,
when customize-live.sh installs the installer from a remote other than the
temporary local one, or when it names the tuna-os remote.
"""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import os
import re
import subprocess
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "live-iso" / "common" / "src"
FETCHER = SRC / "fetch-installer-image.sh"
CUSTOMIZE = SRC / "customize-live.sh"
VERSIONS = ROOT / "image-versions.yaml"
ARCHES = ("x86_64", "aarch64")
APPS = {
    "kde": "org.tunaos.InstallerKde",
    "niri": "org.tunaos.InstallerNiri",
    "cosmic": "org.tunaos.InstallerCosmic",
    "xfce": "org.tunaos.InstallerXfce",
}


def test_every_desktop_installer_app_has_a_pin():
    mapped = dict(re.findall(r'^(\w+)\) INSTALLER_APP="(org\.tunaos\.Installer\w+)"', CUSTOMIZE.read_text(), re.M))
    assert mapped == APPS, "update APPS and image-versions.yaml together"
    block = VERSIONS.read_text().split("  installer_image_digest:\n", 1)[1]
    for desktop in APPS:
        for arch in ARCHES:
            assert re.search(
                rf'^    {desktop}:\n(?:      \w+: "sha256:[0-9a-f]{{64}}"\n)*?      {arch}: "sha256:[0-9a-f]{{64}}"',
                block,
                re.M,
            ), f"{desktop}/{arch} is not pinned"


def test_the_installer_comes_from_the_pinned_image_and_no_remote():
    text = CUSTOMIZE.read_text()
    fetch = text.index("fetch-installer-image.sh")
    imported = text.index("flatpak build-import-bundle --oci", fetch)
    install = text.index('flatpak install --system --noninteractive -y installer-local "${INSTALLER_APP}"', imported)
    assert fetch < imported < install
    # A failed fetch, import or install stops release media.
    assert text[fetch:text.index("\n\tfi\n", install)].count("exit 1") >= 2
    assert "tunaos.org/flatpak" not in text
    assert not re.search(r"flatpak (?:install|remote-add)[^\n]*\btuna-os\b", text)


def _pin(desktop: str, arch: str) -> str:
    block = VERSIONS.read_text().split("  installer_image_digest:\n", 1)[1]
    sect = block.split(f"    {desktop}:\n", 1)[1]
    return re.search(rf'      {arch}: "(sha256:[0-9a-f]{{64}})"', sect).group(1)


def _digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _registry(tmp_path: Path, manifest: bytes, blobs: dict[str, bytes], manifest_digest: str):
    """A directory a plain HTTP server serves as a registry with one image."""
    root = tmp_path / "registry"
    repo = root / "v2/tuna-os/bootc-installer"
    (repo / "manifests").mkdir(parents=True)
    (repo / "blobs").mkdir(parents=True)
    (root / "token").write_text(json.dumps({"token": "anonymous"}))
    (repo / "manifests" / manifest_digest).write_bytes(manifest)
    for digest, data in blobs.items():
        (repo / "blobs" / digest).write_bytes(data)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *args: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _image():
    config = json.dumps({"config": {"Labels": {"org.flatpak.ref": "app/org.tunaos.InstallerKde/x86_64/master"}}}).encode()
    layer = b"layer bytes"
    manifest = json.dumps({
        "schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
        "config": {"mediaType": "application/vnd.oci.image.config.v1+json", "digest": _digest(config), "size": len(config)},
        "layers": [{"mediaType": "application/vnd.oci.image.layer.v1.tar+gzip", "digest": _digest(layer), "size": len(layer)}],
    }).encode()
    return manifest, {_digest(config): config, _digest(layer): layer}


def _fetch(tmp_path: Path, manifest: bytes, blobs: dict[str, bytes], served_as: str):
    versions = tmp_path / "image-versions.yaml"
    versions.write_text(VERSIONS.read_text().replace(_pin("kde", "x86_64"), _digest(manifest)))
    server = _registry(tmp_path, manifest, blobs, served_as)
    try:
        env = {**os.environ, "TUNAOS_INSTALLER_REGISTRY": f"http://127.0.0.1:{server.server_port}"}
        return subprocess.run([str(FETCHER), str(versions), APPS["kde"], str(tmp_path / "oci"), "x86_64"],
                              capture_output=True, text=True, env=env, check=False)
    finally:
        server.shutdown()


@pytest.mark.skipif(not os.access("/usr/bin/curl", os.X_OK), reason="curl is required")
def test_the_pinned_image_becomes_an_oci_layout(tmp_path: Path):
    manifest, blobs = _image()
    result = _fetch(tmp_path, manifest, blobs, _digest(manifest))
    assert result.returncode == 0, result.stderr
    index = json.loads((tmp_path / "oci/index.json").read_text())
    assert index["manifests"][0]["digest"] == _digest(manifest)
    assert index["manifests"][0]["annotations"]["org.opencontainers.image.ref.name"] == "app/org.tunaos.InstallerKde/x86_64/master"
    for digest in [_digest(manifest), *blobs]:
        assert (tmp_path / "oci/blobs/sha256" / digest.split(":")[1]).is_file()


@pytest.mark.skipif(not os.access("/usr/bin/curl", os.X_OK), reason="curl is required")
def test_bytes_that_do_not_match_their_digest_are_refused(tmp_path: Path):
    manifest, blobs = _image()
    tampered = {digest: data + b"!" for digest, data in blobs.items()}
    (tmp_path / "blob").mkdir()
    assert _fetch(tmp_path / "blob", manifest, tampered, _digest(manifest)).returncode != 0
    # A registry that answers the pinned digest with another manifest.
    other = manifest.replace(b"layer.v1.tar+gzip", b"layer.v1.tar")
    versions_pin = _digest(manifest)
    (tmp_path / "swap").mkdir()
    swapped = tmp_path / "swap"
    versions = swapped / "image-versions.yaml"
    versions.write_text(VERSIONS.read_text().replace(_pin("kde", "x86_64"), versions_pin))
    server = _registry(swapped, other, blobs, versions_pin)
    try:
        env = {**os.environ, "TUNAOS_INSTALLER_REGISTRY": f"http://127.0.0.1:{server.server_port}"}
        bad = subprocess.run([str(FETCHER), str(versions), APPS["kde"], str(swapped / "oci"), "x86_64"],
                             capture_output=True, text=True, env=env, check=False)
    finally:
        server.shutdown()
    assert bad.returncode != 0


def test_an_unpinned_app_or_arch_is_refused(tmp_path: Path):
    for args in ([APPS["kde"], str(tmp_path / "a"), "riscv64"], ["org.bootcinstaller.Installer", str(tmp_path / "b"), "x86_64"]):
        result = subprocess.run([str(FETCHER), str(VERSIONS), *args], capture_output=True, text=True, check=False)
        assert result.returncode != 0
