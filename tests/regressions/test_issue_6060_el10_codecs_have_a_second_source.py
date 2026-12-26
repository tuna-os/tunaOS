"""tunaOS#6060: no EL10 image could build while negativo17.org was down.

The site refused every connection on 2026-12-22 (Build Yellowfin, run
51116477950) and the base stage has no codecs without it. RPM Fusion now
supplies them when the site does not answer.

Falsification: behavioural. The tests run the multimedia block of
10-base-packages.sh with fake `curl`, `dnf` and `ffmpeg` commands. Remove the
fallback, its gpgcheck, the committed key or the decoder check, and a test
fails.
"""

from __future__ import annotations

import configparser
import hashlib
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/10-base-packages.sh"
KEY = ROOT / "build_scripts/keys/RPM-GPG-KEY-rpmfusion-free-el-10"
DECODERS = " V....D h264 H.264\n V....D hevc HEVC\n"
NEGATIVO = "[epel-multimedia]\nbaseurl=https://negativo17.org/repos/multimedia/epel-10/$basearch/\nenabled=1\ngpgcheck=1\n"


def block() -> str:
    text = SCRIPT.read_text()
    start = text.index("\tmultimedia_repo=epel-multimedia\n")
    end = text.index("\tif [[ $IS_ALMALINUX == true ]]", start)
    return text[start:end]


def build(tmp_path: Path, *, up: bool, v2: bool = False, decoders: str = DECODERS, dnf_rc: int = 0):
    """Run the block; return the process, the repo files and the dnf arguments."""
    repos = tmp_path / "etc/yum.repos.d"
    repos.mkdir(parents=True)
    (tmp_path / "negativo.repo").write_text(NEGATIVO)
    (tmp_path / "decoders").write_text(decoders)
    script = block().replace("/etc/", f"{tmp_path}/etc/").replace("/run/context", str(ROOT))
    # The repo file must name the path in the image.
    script = script.replace(f"gpgkey=file://{tmp_path}/etc/", "gpgkey=file:///etc/")
    prelude = f"""
set -euo pipefail
curl() {{ {f"cp {tmp_path}/negativo.repo {repos}/epel-multimedia.repo" if up else "return 7"}; }}
dnf_retry() {{ printf '%s\\n' "$@" >{tmp_path}/dnf; return {dnf_rc}; }}
ffmpeg() {{ cat {tmp_path}/decoders; }}
is_x86_64_v2() {{ {"true" if v2 else "false"}; }}
"""
    result = subprocess.run(
        ["bash", "-c", prelude + script], check=False, capture_output=True, text=True
    )
    files = {path.name: path.read_text() for path in repos.iterdir()}
    dnf = (tmp_path / "dnf").read_text().split() if (tmp_path / "dnf").exists() else []
    return result, files, dnf


def test_negativo17_stays_the_first_source(tmp_path):
    result, files, dnf = build(tmp_path, up=True)
    assert result.returncode == 0, result.stderr
    assert list(files) == ["epel-multimedia.repo"]
    assert "enabled=0" in files["epel-multimedia.repo"]
    assert {"--enablerepo=epel-multimedia", "ffmpeg", "libavcodec"} <= set(dnf)
    assert "::warning" not in result.stdout


def test_rpm_fusion_supplies_the_codecs_when_the_site_is_down(tmp_path):
    result, files, dnf = build(tmp_path, up=False)
    assert result.returncode == 0, result.stderr
    assert list(files) == ["rpmfusion-free-updates.repo"]
    assert {
        "--enablerepo=rpmfusion-free-updates",
        "ffmpeg",
        "ffmpeg-libs",
        "gstreamer1-plugin-libav",
    } <= set(dnf)
    assert not any(arg.startswith(("--skip", "--nobest", "--nogpg")) for arg in dnf)
    assert "::warning" in result.stdout


def test_the_second_source_is_verified_with_the_committed_key(tmp_path):
    _, files, _ = build(tmp_path, up=False)
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(files["rpmfusion-free-updates.repo"])
    repo = parser["rpmfusion-free-updates"]
    assert repo["gpgcheck"] == "1"
    assert repo["enabled"] == "0"
    assert repo["metalink"].startswith("https://")
    path = repo["gpgkey"].removeprefix("file://")
    assert (tmp_path / path.lstrip("/")).read_bytes() == KEY.read_bytes()
    # Equal to the key in EPEL's distribution-gpg-keys 1.125.
    assert hashlib.sha256(KEY.read_bytes()).hexdigest() == (
        "014cf06a6313bde15157f26effdb3658df2cf6929902e4cbb3b5b1cb59d46152"
    )


@pytest.mark.parametrize("up", [True, False])
def test_the_v2_images_read_the_x86_64_tree(tmp_path, up):
    """Neither site publishes an x86_64_v2 tree."""
    result, files, _ = build(tmp_path, up=up, v2=True)
    assert result.returncode == 0, result.stderr
    (text,) = files.values()
    assert "$basearch" not in text
    assert re.search(r"(/x86_64/|arch=x86_64)$", text, re.MULTILINE)


@pytest.mark.parametrize("up", [True, False])
@pytest.mark.parametrize("codec", ["h264", "hevc"])
def test_a_missing_decoder_stops_the_build(tmp_path, up, codec):
    decoders = "".join(line for line in DECODERS.splitlines(True) if codec not in line)
    result, _, _ = build(tmp_path, up=up, decoders=decoders)
    assert result.returncode != 0
    assert codec in result.stderr


def test_a_failed_install_stops_the_build(tmp_path):
    result, _, _ = build(tmp_path, up=False, dnf_rc=1)
    assert result.returncode != 0


@pytest.mark.parametrize(
    "script", [SCRIPT, ROOT / "build_scripts/overlay/overrides/nvidia/20-nvidia.sh"]
)
def test_a_stalled_server_cannot_hold_back_the_second_source(script):
    """`--connect-timeout` does not bound a server that connects and then stalls."""
    text = re.sub(r"\\\n\s*", " ", script.read_text())
    fetches = [
        line
        for line in text.splitlines()
        if "curl" in line and "negativo17.org/repos" in line and not line.lstrip().startswith("#")
    ]
    assert fetches
    for line in fetches:
        assert re.search(r"--max-time [1-9]\d*\b", line), line
