"""Pantheon ebuilds in the in-repo gentoo-overlay/ (tunaOS#5436, sub-issue of #4731).

Slices so far: granite 7, pantheon-wayland, granite 6, gala, wingpanel,
switchboard, eight panel indicators, quick settings and the polkit agent. Each
ebuild compiles the upstream elementary release tarball, and its Manifest pins
BLAKE2B, SHA256 and SHA512.
"""

from __future__ import annotations

import hashlib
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
    "x11-misc/wingpanel-indicator-ayatana": [("wingpanel-indicator-ayatana", "2.0.3")],
    "x11-misc/wingpanel-indicator-bluetooth": [("wingpanel-indicator-bluetooth", "8.0.0")],
    "x11-misc/wingpanel-indicator-datetime": [("wingpanel-indicator-datetime", "2.4.2")],
    "x11-misc/wingpanel-indicator-network": [("wingpanel-indicator-network", "8.0.1")],
    "x11-misc/wingpanel-indicator-notifications": [
        ("wingpanel-indicator-notifications", "7.1.1")
    ],
    "x11-misc/wingpanel-indicator-power": [("wingpanel-indicator-power", "8.0.2")],
    "x11-misc/wingpanel-indicator-session": [("wingpanel-indicator-session", "2.3.1")],
    "x11-misc/wingpanel-indicator-sound": [("wingpanel-indicator-sound", "8.0.3")],
    "x11-misc/wingpanel-quick-settings": [("wingpanel-quick-settings", "1.4.0")],
    "pantheon-extra/pantheon-agent-polkit": [("pantheon-agent-polkit", "8.1.0")],
}
CASES = [(d, n, v) for d, vs in sorted(EBUILDS.items()) for n, v in vs]
SOURCE_REPO = {
    "granite": "granite",
    "pantheon-wayland": "pantheon-wayland",
    "gala": "gala",
    "wingpanel": "wingpanel",
    "switchboard": "settings",
    "wingpanel-indicator-ayatana": "wingpanel-indicator-ayatana",
    "wingpanel-indicator-bluetooth": "wingpanel-indicator-bluetooth",
    "wingpanel-indicator-datetime": "wingpanel-indicator-datetime",
    "wingpanel-indicator-network": "wingpanel-indicator-network",
    "wingpanel-indicator-notifications": "wingpanel-indicator-notifications",
    "wingpanel-indicator-power": "wingpanel-indicator-power",
    "wingpanel-indicator-session": "wingpanel-indicator-session",
    "wingpanel-indicator-sound": "wingpanel-indicator-sound",
    "wingpanel-quick-settings": "quick-settings",
    "pantheon-agent-polkit": "pantheon-agent-polkit",
}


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
    assert len([ln for ln in lines if ln.startswith("DIST ")]) == len(
        EBUILDS[pkgdir]
    )


@pytest.mark.parametrize(("pkgdir", "name", "version"), CASES)
def test_ebuild_builds_from_the_upstream_elementary_tarball(
    pkgdir: str, name: str, version: str
) -> None:
    text = (OVERLAY / pkgdir / f"{name}-{version}.ebuild").read_text()
    assert "EAPI=8" in text
    match = re.search(
        r'^SRC_URI="https://github\.com/elementary/([^/]+)/archive/(?:refs/tags/)?([^\s"]+) -> ([^"]+)"$',
        text,
        re.M,
    )
    assert match
    repo, archive, distfile = match.groups()
    repo = repo.replace("${PN}", name)
    archive = archive.replace("${PV}", version)
    distfile = distfile.replace("${P}", f"{name}-{version}")
    assert repo == SOURCE_REPO[name]
    assert archive == f"{version}.tar.gz"
    assert distfile == f"{name}-{version}.tar.gz"
    assert "pimvullers" not in re.sub(r"(?m)^#.*$", "", text)


def test_switchboard_build_needs_sassc() -> None:
    # data/styles/meson.build calls find_program('sassc') unconditionally.
    text = (OVERLAY / "x11-misc/switchboard/switchboard-8.0.3.ebuild").read_text()
    bdepend = re.search(r'BDEPEND="(.*?)"', text, re.S)
    assert bdepend and "dev-lang/sassc" in bdepend.group(1)


# Top directory of each pinned upstream archive. Portage stops in src_prepare
# when ${S} does not exist, and the text checks above cannot see that.
ARCHIVE_TOP_DIR = {
    "granite-7.8.1": "${P}",
    "granite-6.2.0": "${P}",
    "pantheon-wayland-1.1.0": "${P}",
    "gala-8.6.2": "${P}",
    "wingpanel-8.0.4": "${P}",
    # elementary/switchboard was renamed elementary/settings.
    "switchboard-8.0.3": "settings-8.0.3",
    "wingpanel-indicator-ayatana-2.0.3": "${P}",
    "wingpanel-indicator-bluetooth-8.0.0": "panel-bluetooth-8.0.0",
    "wingpanel-indicator-datetime-2.4.2": "panel-datetime-2.4.2",
    "wingpanel-indicator-network-8.0.1": "panel-network-8.0.1",
    "wingpanel-indicator-notifications-7.1.1": "panel-notifications-7.1.1",
    "wingpanel-indicator-power-8.0.2": "panel-power-8.0.2",
    "wingpanel-indicator-session-2.3.1": "${P}",
    "wingpanel-indicator-sound-8.0.3": "panel-sound-8.0.3",
    "wingpanel-quick-settings-1.4.0": "quick-settings-1.4.0",
    "pantheon-agent-polkit-8.1.0": "${P}",
}


def test_archive_top_dir_map_covers_every_ebuild() -> None:
    assert set(ARCHIVE_TOP_DIR) == {f"{n}-{v}" for _, n, v in CASES}


@pytest.mark.parametrize(("pkgdir", "name", "version"), CASES)
def test_source_dir_matches_the_archive_top_directory(
    pkgdir: str, name: str, version: str
) -> None:
    text = (OVERLAY / pkgdir / f"{name}-{version}.ebuild").read_text()
    m = re.search(r'(?m)^S="\$\{WORKDIR\}/([^"]+)"$', text)
    actual = m.group(1) if m else "${P}"
    actual = actual.replace("${PV}", version)
    assert actual == ARCHIVE_TOP_DIR[f"{name}-{version}"]


def test_switchboard_updates_the_icon_and_desktop_caches() -> None:
    text = (OVERLAY / "x11-misc/switchboard/switchboard-8.0.3.ebuild").read_text()
    assert re.search(r"inherit [^\n]*\bxdg\b", text)
    assert "xdg_pkg_postinst" in text and "xdg_pkg_postrm" in text


def test_quick_settings_patch_is_pinned_in_the_manifest() -> None:
    patch = OVERLAY / "x11-misc/wingpanel-quick-settings/files/drop-packagekit-dependency.patch"
    data = patch.read_bytes()
    line = (OVERLAY / "x11-misc/wingpanel-quick-settings/Manifest").read_text().splitlines()
    expected = (
        f"AUX {patch.name} {len(data)} BLAKE2B {hashlib.blake2b(data).hexdigest()} "
        f"SHA256 {hashlib.sha256(data).hexdigest()} SHA512 {hashlib.sha512(data).hexdigest()}"
    )
    assert expected in line
