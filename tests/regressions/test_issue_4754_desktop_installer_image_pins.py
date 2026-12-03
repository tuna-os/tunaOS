"""tunaOS#4754: the KDE, Niri, COSMIC and XFCE live media installed an
installer Flatpak from the unsigned tuna-os remote with no reviewed pin.

Falsification: these tests fail when a desktop's installer app is mapped in
customize-live.sh without a digest pin for both architectures, when the
verifier accepts a digest other than the pin, or when the install runs before
(or without) the verifier.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "live-iso" / "common" / "src"
VERIFIER = SRC / "verify-installer-image-digest.sh"
CUSTOMIZE = SRC / "customize-live.sh"
VERSIONS = ROOT / "image-versions.yaml"
ARCHES = ("x86_64", "aarch64")
OCI = {"x86_64": "amd64", "aarch64": "arm64"}
APPS = {
    "kde": "org.tunaos.InstallerKde",
    "niri": "org.tunaos.InstallerNiri",
    "cosmic": "org.tunaos.InstallerCosmic",
    "xfce": "org.tunaos.InstallerXfce",
}


def test_every_tuna_os_remote_installer_app_has_a_pin():
    mapped = dict(re.findall(r'^(\w+)\) INSTALLER_APP="(org\.tunaos\.Installer\w+)"', CUSTOMIZE.read_text(), re.M))
    assert mapped == APPS, "update APPS and image-versions.yaml together"
    text = VERSIONS.read_text()
    block = text.split("  installer_image_digest:\n", 1)[1]
    for desktop in APPS:
        for arch in ARCHES:
            assert re.search(
                rf'^    {desktop}:\n(?:      \w+: "sha256:[0-9a-f]{{64}}"\n)*?      {arch}: "sha256:[0-9a-f]{{64}}"',
                block,
                re.M,
            ), f"{desktop}/{arch} is not pinned"


def test_install_is_gated_by_the_verifier():
    text = CUSTOMIZE.read_text()
    verify = text.index("verify-installer-image-digest.sh")
    install = text.index('flatpak install --system --noninteractive -y tuna-os "${INSTALLER_APP}"')
    assert verify < install
    assert "exit 1; }" in text[verify:install]


def _run(tmp_path: Path, desktop: str, arch: str, served: str):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    index = tmp_path / "index.json"
    index.write_text(
        json.dumps(
            {
                "Results": [
                    {
                        "Name": "tuna-os/bootc-installer",
                        "Images": [
                            {
                                "Digest": served,
                                "Architecture": OCI[arch],
                                "Tags": [desktop],
                                "Labels": {"org.flatpak.ref": f"app/{APPS[desktop]}/{arch}/master"},
                            }
                        ],
                    }
                ]
            }
        )
    )
    curl = fake_bin / "curl"
    curl.write_text('#!/usr/bin/env bash\ncat "$INDEX"\n')
    curl.chmod(0o755)
    env = {**os.environ, "PATH": f"{fake_bin}:{os.environ['PATH']}", "INDEX": str(index)}
    return subprocess.run(
        [str(VERIFIER), str(VERSIONS), APPS[desktop], arch], capture_output=True, text=True, env=env, check=False
    )


def _pin(desktop: str, arch: str) -> str:
    block = VERSIONS.read_text().split("  installer_image_digest:\n", 1)[1]
    sect = block.split(f"    {desktop}:\n", 1)[1]
    return re.search(rf'      {arch}: "(sha256:[0-9a-f]{{64}})"', sect).group(1)


@pytest.mark.parametrize("arch", ARCHES)
@pytest.mark.parametrize("desktop", APPS)
def test_verifier_accepts_pin_and_rejects_anything_else(tmp_path: Path, desktop: str, arch: str):
    (tmp_path / "ok").mkdir()
    ok = _run(tmp_path / "ok", desktop, arch, _pin(desktop, arch))
    assert ok.returncode == 0, ok.stderr
    (tmp_path / "bad").mkdir()
    bad = _run(tmp_path / "bad", desktop, arch, "sha256:" + "0" * 64)
    assert bad.returncode != 0
    assert "pinned" in bad.stderr
