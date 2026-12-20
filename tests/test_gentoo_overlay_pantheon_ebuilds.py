"""Pantheon ebuilds in the in-repo gentoo-overlay/ (tunaOS#5436, sub-issue of #4731).

Slices so far: granite 7, pantheon-wayland, then granite 6, gala, wingpanel and switchboard. Each ebuild compiles the upstream
elementary release tarball, and its Manifest pins BLAKE2B, SHA256 and SHA512.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

OVERLAY = Path(__file__).resolve().parents[1] / "gentoo-overlay"
# package dir -> every (name, version) ebuild it carries
EBUILDS = {
    "dev-libs/granite": [("granite", "7.8.1"), ("granite", "6.2.0")],
    "pantheon-base/pantheon-wayland": [("pantheon-wayland", "1.1.0")],
    "x11-wm/gala": [("gala", "8.6.2")],
    "x11-misc/wingpanel": [("wingpanel", "8.0.4")],
    "x11-misc/switchboard": [("switchboard", "8.0.3")],
}
CASES = [(d, n, v) for d, vs in sorted(EBUILDS.items()) for n, v in vs]


@pytest.mark.parametrize(("pkgdir", "name", "version"), CASES)
def test_ebuild_has_a_manifest_pinning_all_required_hashes(
    pkgdir: str, name: str, version: str
) -> None:
    pkg = OVERLAY / pkgdir
    assert (pkg / f"{name}-{version}.ebuild").is_file()
    lines = (pkg / "Manifest").read_text().splitlines()
    pattern = re.compile(
        rf"DIST {name}-{version}\.tar\.gz \d+ BLAKE2B [0-9a-f]{{128}} "
        rf"SHA256 [0-9a-f]{{64}} SHA512 [0-9a-f]{{128}}"
    )
    assert [ln for ln in lines if pattern.fullmatch(ln)], lines
    assert len(lines) == len(EBUILDS[pkgdir])


@pytest.mark.parametrize(("pkgdir", "name", "version"), CASES)
def test_ebuild_builds_from_the_upstream_elementary_tarball(
    pkgdir: str, name: str, version: str
) -> None:
    text = (OVERLAY / pkgdir / f"{name}-{version}.ebuild").read_text()
    assert "EAPI=8" in text
    assert re.search(
        r'SRC_URI="https://github\.com/elementary/\$\{PN\}/archive/[^"]*\$\{PV\}\.tar\.gz',
        text,
    )
    assert "pimvullers" not in re.sub(r"(?m)^#.*$", "", text)


def test_switchboard_build_needs_sassc() -> None:
    # data/styles/meson.build calls find_program('sassc') unconditionally.
    text = (OVERLAY / "x11-misc/switchboard/switchboard-8.0.3.ebuild").read_text()
    bdepend = re.search(r'BDEPEND="(.*?)"', text, re.S)
    assert bdepend and "dev-lang/sassc" in bdepend.group(1)
