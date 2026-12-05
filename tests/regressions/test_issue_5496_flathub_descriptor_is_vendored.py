"""#5496: a Flathub outage must not fail an image build.

dl.flathub.org answered with a redirect loop on 2026-12-04 (curl exit 47). That
failed the marlin nightly (run 47260493206) and the Icefish niri build (run
47344200167), because both downloaded flathub.flatpakrepo at build time. The
descriptor is vendored; no build path may fetch it again.
"""

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENDORED = ROOT / "build_scripts" / "assets" / "flathub.flatpakrepo"
URL = re.compile(r"dl\.flathub\.org/repo/flathub\.flatpakrepo")


def test_the_vendored_descriptor_is_flathubs():
    data = VENDORED.read_bytes()
    assert hashlib.sha256(data).hexdigest() == (
        "3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a"
    )
    assert b"Url=https://dl.flathub.org/repo/" in data


def test_no_build_path_downloads_the_descriptor():
    paths = [*ROOT.glob("Containerfile*"), *(ROOT / "build_scripts").rglob("*.sh")]
    paths += list((ROOT / "icefish").rglob("*.nix"))
    offenders = [
        str(p.relative_to(ROOT))
        for p in paths
        if p.is_file() and URL.search(p.read_text(errors="replace"))
    ]
    assert offenders == []
