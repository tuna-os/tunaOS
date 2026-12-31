"""The preflight's expected line is pinned to the fisherman commit it was read from.

tunaOS#4904: the check passes only on fisherman's post-validation disk error.
A fisherman bump that reorders validation must fail loudly, so the pin file
and image-versions.yaml have to name the same commit.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN = ROOT / "scripts" / "live-media-preflight.pin"


def _pin() -> dict[str, str]:
    out = {}
    for line in PIN.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            k, _, v = line.partition("=")
            out[k.strip()] = v.strip()
    return out


def _versions_fisherman() -> str:
    m = re.search(r'^\s{2}fisherman:\s*"([0-9a-f]{40})"', (ROOT / "image-versions.yaml").read_text(), re.M)
    assert m, "image-versions.yaml has no fisherman pin"
    return m.group(1)


def test_pin_matches_the_pinned_fisherman_commit() -> None:
    assert _pin()["fisherman"] == _versions_fisherman(), (
        "fisherman was bumped in image-versions.yaml: re-read its validation order, "
        "then update fisherman= and expected= in scripts/live-media-preflight.pin"
    )


def test_expected_line_is_the_disk_stat_error() -> None:
    exp = _pin()["expected"]
    assert exp.startswith("fisherman: fatal: invalid recipe: disk /never-a-device:")


def test_script_reads_the_pin_file() -> None:
    src = (ROOT / "scripts" / "live-media-preflight.sh").read_text()
    assert "live-media-preflight.pin" in src
