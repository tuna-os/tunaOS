"""Pantheon ebuilds in the in-repo gentoo-overlay/ (tunaOS#5436, sub-issue of #4731).

First slice: granite 7 and pantheon-wayland. Each ebuild compiles the upstream
elementary release tarball, and its Manifest pins BLAKE2B, SHA256 and SHA512.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

OVERLAY = Path(__file__).resolve().parents[1] / "gentoo-overlay"
EBUILDS = {
    "dev-libs/granite": ("granite", "7.8.1"),
    "pantheon-base/pantheon-wayland": ("pantheon-wayland", "1.1.0"),
}


@pytest.mark.parametrize("pkgdir", sorted(EBUILDS))
def test_ebuild_has_a_manifest_pinning_all_required_hashes(pkgdir: str) -> None:
    name, version = EBUILDS[pkgdir]
    pkg = OVERLAY / pkgdir
    assert (pkg / f"{name}-{version}.ebuild").is_file()
    lines = (pkg / "Manifest").read_text().splitlines()
    assert len(lines) == 1
    m = re.fullmatch(
        rf"DIST {name}-{version}\.tar\.gz \d+ BLAKE2B [0-9a-f]{{128}} "
        rf"SHA256 [0-9a-f]{{64}} SHA512 [0-9a-f]{{128}}",
        lines[0],
    )
    assert m, lines[0]


@pytest.mark.parametrize("pkgdir", sorted(EBUILDS))
def test_ebuild_builds_from_the_upstream_elementary_tarball(pkgdir: str) -> None:
    name, version = EBUILDS[pkgdir]
    text = (OVERLAY / pkgdir / f"{name}-{version}.ebuild").read_text()
    assert "EAPI=8" in text
    assert re.search(
        r'SRC_URI="https://github\.com/elementary/\$\{PN\}/archive/[^"]*\$\{PV\}\.tar\.gz',
        text,
    )
    assert "pimvullers" not in re.sub(r"(?m)^#.*$", "", text)
