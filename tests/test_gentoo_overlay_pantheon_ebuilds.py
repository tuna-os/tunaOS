"""Pantheon ebuilds in the in-repo gentoo-overlay/ (tunaOS#5436, sub-issue of #4731).

Slices so far: granite 7, pantheon-wayland, granite 6, gala, wingpanel,
switchboard, eight panel indicators, quick settings, the polkit agent, the
session layer (settings-daemon, session-settings, default-settings,
notifications, dock, applications-menu), and the login, theme and basic-app
layer (greeter, initial-setup, bluetooth-daemon, icons, stylesheet,
wallpapers, terminal, files), and the Switchboard settings plugs. Each ebuild compiles the upstream
elementary release tarball, and its Manifest pins BLAKE2B, SHA256 and SHA512.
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
    "pantheon-base/settings-daemon": [("settings-daemon", "8.5.0")],
    "pantheon-base/session-settings": [("session-settings", "9.0.0")],
    "pantheon-base/default-settings": [("default-settings", "8.1.1")],
    "pantheon-base/notifications": [("notifications", "8.1.2")],
    "pantheon-base/dock": [("dock", "8.3.3")],
    "pantheon-base/applications-menu": [("applications-menu", "8.0.4")],
    "pantheon-base/greeter": [("greeter", "8.1.2")],
    "pantheon-base/initial-setup": [("initial-setup", "8.0.1")],
    "pantheon-base/bluetooth-daemon": [("bluetooth-daemon", "8.0.0")],
    "pantheon-base/icons": [("icons", "8.2.0")],
    "pantheon-base/stylesheet": [("stylesheet", "8.2.2")],
    "pantheon-base/wallpapers": [("wallpapers", "8.0.0")],
    "pantheon-base/terminal": [("terminal", "8.1.0")],
    "pantheon-base/files": [("files", "7.3.3")],
    "x11-misc/switchboard-plug-bluetooth": [("switchboard-plug-bluetooth", "8.0.2")],
    "x11-misc/switchboard-plug-datetime": [("switchboard-plug-datetime", "8.1.0")],
    "x11-misc/switchboard-plug-desktop": [("switchboard-plug-desktop", "8.3.0")],
    "x11-misc/switchboard-plug-display": [("switchboard-plug-display", "8.0.3")],
    "x11-misc/switchboard-plug-keyboard": [("switchboard-plug-keyboard", "8.1.1")],
    "x11-misc/switchboard-plug-locale": [("switchboard-plug-locale", "8.0.4")],
    "x11-misc/switchboard-plug-mouse-touchpad": [("switchboard-plug-mouse-touchpad", "8.1.0")],
    "x11-misc/switchboard-plug-network": [("switchboard-plug-network", "8.2.0")],
    "x11-misc/switchboard-plug-power": [("switchboard-plug-power", "8.1.0")],
    "x11-misc/switchboard-plug-sound": [("switchboard-plug-sound", "8.0.3")],
    "x11-misc/switchboard-plug-user-accounts": [("switchboard-plug-user-accounts", "8.0.1")],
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
    "settings-daemon": "settings-daemon",
    "session-settings": "session-settings",
    "default-settings": "default-settings",
    "notifications": "notifications",
    "dock": "dock",
    "applications-menu": "applications-menu",
    "greeter": "greeter",
    "initial-setup": "initial-setup",
    "bluetooth-daemon": "bluetooth-daemon",
    "icons": "icons",
    "stylesheet": "stylesheet",
    "wallpapers": "wallpapers",
    "terminal": "terminal",
    "files": "files",
    "switchboard-plug-bluetooth": "settings-bluetooth",
    "switchboard-plug-datetime": "settings-datetime",
    "switchboard-plug-desktop": "settings-desktop",
    "switchboard-plug-display": "settings-display",
    "switchboard-plug-keyboard": "settings-keyboard",
    "switchboard-plug-locale": "settings-locale",
    "switchboard-plug-mouse-touchpad": "settings-mouse-touchpad",
    "switchboard-plug-network": "settings-network",
    "switchboard-plug-power": "settings-power",
    "switchboard-plug-sound": "settings-sound",
    "switchboard-plug-user-accounts": "settings-useraccounts",
}
# Extra distfiles beside the release tarball, by package.
EXTRA_DISTFILES = {"x11-misc/wingpanel": ["wingpanel-vapi-8bc5eeb8.tar.gz"]}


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
    ) + len(EXTRA_DISTFILES.get(pkgdir, []))


@pytest.mark.parametrize(("pkgdir", "name", "version"), CASES)
def test_ebuild_builds_from_the_upstream_elementary_tarball(
    pkgdir: str, name: str, version: str
) -> None:
    text = (OVERLAY / pkgdir / f"{name}-{version}.ebuild").read_text()
    assert "EAPI=8" in text
    match = re.search(
        r'^SRC_URI="https://github\.com/elementary/([^/]+)/archive/(?:refs/tags/)?([^\s"]+) -> ([^"]+)"$',
        text,
        re.MULTILINE,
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
    bdepend = re.search(r'BDEPEND="(.*?)"', text, re.DOTALL)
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
    "settings-daemon-8.5.0": "${P}",
    "session-settings-9.0.0": "${P}",
    "default-settings-8.1.1": "${P}",
    "notifications-8.1.2": "${P}",
    "dock-8.3.3": "${P}",
    "applications-menu-8.0.4": "${P}",
    "greeter-8.1.2": "${P}",
    "initial-setup-8.0.1": "${P}",
    "bluetooth-daemon-8.0.0": "${P}",
    "icons-8.2.0": "${P}",
    "stylesheet-8.2.2": "${P}",
    "wallpapers-8.0.0": "${P}",
    "terminal-8.1.0": "${P}",
    "files-7.3.3": "${P}",
    "switchboard-plug-bluetooth-8.0.2": "settings-bluetooth-8.0.2",
    "switchboard-plug-datetime-8.1.0": "settings-datetime-8.1.0",
    "switchboard-plug-desktop-8.3.0": "settings-desktop-8.3.0",
    "switchboard-plug-display-8.0.3": "settings-display-8.0.3",
    "switchboard-plug-keyboard-8.1.1": "settings-keyboard-8.1.1",
    "switchboard-plug-locale-8.0.4": "settings-locale-8.0.4",
    "switchboard-plug-mouse-touchpad-8.1.0": "settings-mouse-touchpad-8.1.0",
    "switchboard-plug-network-8.2.0": "settings-network-8.2.0",
    "switchboard-plug-power-8.1.0": "settings-power-8.1.0",
    "switchboard-plug-sound-8.0.3": "settings-sound-8.0.3",
    "switchboard-plug-user-accounts-8.0.1": "settings-useraccounts-8.0.1",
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


@pytest.mark.parametrize(
    ("pkgdir", "patch_name"),
    [
        ("x11-misc/wingpanel-quick-settings", "drop-packagekit-dependency.patch"),
        ("pantheon-base/settings-daemon", "drop-packagekit.patch"),
        ("pantheon-base/greeter", "hex-colors.patch"),
        ("pantheon-base/greeter", "mutter-50.patch"),
        ("pantheon-base/greeter", "wayland-session.patch"),
        ("x11-misc/wingpanel", "mutter-50.patch"),
        ("x11-misc/wingpanel-indicator-ayatana", "wingpanel-8.patch"),
    ],
)
def test_patch_is_applied_and_pinned_in_the_manifest(pkgdir: str, patch_name: str) -> None:
    pkg = OVERLAY / pkgdir
    data = (pkg / "files" / patch_name).read_bytes()
    expected = (
        f"AUX {patch_name} {len(data)} BLAKE2B {hashlib.blake2b(data).hexdigest()} "
        f"SHA256 {hashlib.sha256(data).hexdigest()} SHA512 {hashlib.sha512(data).hexdigest()}"
    )
    assert expected in (pkg / "Manifest").read_text().splitlines()
    ebuild = next(pkg.glob("*.ebuild")).read_text()
    assert f"${{FILESDIR}}/{patch_name}" in ebuild


def test_settings_daemon_does_not_build_against_packagekit() -> None:
    # ::gentoo has no PackageKit, so packagekit-glib2 cannot be resolved there.
    pkg = OVERLAY / "pantheon-base/settings-daemon"
    patch = (pkg / "files/drop-packagekit.patch").read_text()
    assert "-pk_dep = dependency('packagekit-glib2')" in patch
    assert "-        pk_dep" in patch
    # UbuntuDrivers.vala is the other PackageKit user; upstream enables it.
    ebuild = (pkg / "settings-daemon-8.5.0.ebuild").read_text()
    assert "-Dubuntu_drivers=false" in ebuild


def test_quick_settings_keeps_no_packagekit_calls() -> None:
    # Without packagekit-glib2 valac has no Pk namespace, so dropping the meson
    # dependency alone leaves EndSessionDialog.vala unable to compile.
    pkg = OVERLAY / "x11-misc/wingpanel-quick-settings"
    patch = (pkg / "files/drop-packagekit-dependency.patch").read_text()
    assert "+++ b/src/Widgets/EndSessionDialog.vala" in patch
    lines = patch.split("+++ b/src/Widgets/EndSessionDialog.vala")[1].split("\ndiff ")[0]
    removed = [line[1:] for line in lines.splitlines() if line.startswith("-")]
    added = [line[1:] for line in lines.splitlines() if line.startswith("+")]
    # Every use in release 1.4.0.
    for symbol in (
        "Pk.OfflineAction",
        "Pk.offline_get_prepared_ids",
        "Pk.offline_trigger",
        "Pk.offline_get_action",
        "Pk.offline_cancel",
    ):
        assert any(symbol in line for line in removed), symbol
    assert not [line for line in added if "Pk." in line or "offline" in line]
    # Shutdown must still work without the update check.
    assert any("shutdown ();" in line for line in added)


def test_session_settings_needs_no_removed_autostart_files() -> None:
    # gnome-settings-daemon 49 dropped its autostart files; session-settings
    # reads them when it finds an older version, and then also needs orca.
    text = (OVERLAY / "pantheon-base/session-settings/session-settings-9.0.0.ebuild").read_text()
    assert ">=gnome-base/gnome-settings-daemon-49" in text


def test_default_settings_drops_the_ubuntu_only_terminal_key() -> None:
    # The media-keys `terminal` key exists only in Ubuntu's
    # gnome-settings-daemon; see build_scripts/desktop/pantheon-terminal-shortcut.sh.
    text = (OVERLAY / "pantheon-base/default-settings/default-settings-8.1.1.ebuild").read_text()
    assert "/^terminal=/d" in text


def _depend(pkgdir: str, name: str, variable: str) -> str:
    version = dict(EBUILDS[pkgdir])[name]
    text = (OVERLAY / pkgdir / f"{name}-{version}.ebuild").read_text()
    match = re.search(rf'(?m)^{variable}="(.*?)"', text, re.DOTALL)
    assert match, f"{name} has no {variable}"
    return match.group(1)


def test_bluetooth_indicator_pulls_in_the_bluetooth_daemon() -> None:
    # The daemon ships the io.elementary.desktop.bluetooth schema. Without it
    # wingpanel crash-looped (gurnard run 46154695400).
    rdepend = _depend(
        "x11-misc/wingpanel-indicator-bluetooth", "wingpanel-indicator-bluetooth", "RDEPEND"
    )
    assert "pantheon-base/bluetooth-daemon" in rdepend.split()


def test_greeter_pulls_in_what_it_starts() -> None:
    # MainWindow.vala starts Initial Setup when the disk has no account. The
    # compositor reads gala's background schema and starts wingpanel, the
    # notification server and the settings daemon.
    rdepend = _depend("pantheon-base/greeter", "greeter", "RDEPEND").split()
    for package in (
        "pantheon-base/initial-setup",
        "pantheon-base/notifications",
        "pantheon-base/settings-daemon",
        "x11-misc/wingpanel",
        "x11-wm/gala",
    ):
        assert package in rdepend
    # Initial Setup's polkit rule names the lightdm user. ::gentoo runs the
    # greeter as root unless USE=non-root.
    assert "x11-misc/lightdm[non-root]" in rdepend


def test_greeter_runs_as_a_wayland_session() -> None:
    # mutter 49 dropped X11 sessions; LightDM starts an X server by default.
    patch = (OVERLAY / "pantheon-base/greeter/files/wayland-session.patch").read_text()
    assert "+X-LightDM-Session-Type=wayland" in patch.splitlines()


def test_icons_install_nothing_in_the_root_directory() -> None:
    # Upstream installs /.VolumeIcon.icns and /.VolumeIcon.png by default.
    text = (OVERLAY / "pantheon-base/icons/icons-8.2.0.ebuild").read_text()
    assert "-Dvolume_icons=false" in text


@pytest.mark.parametrize(("pkgdir", "name", "version"), CASES)
def test_dependencies_use_atoms_that_gentoo_can_resolve(
    pkgdir: str, name: str, version: str
) -> None:
    text = (OVERLAY / pkgdir / f"{name}-{version}.ebuild").read_text()
    atoms = re.sub(r"(?m)#.*$", "", text).split()
    # Measured in ::gentoo on 2026-12-22: mutter is x11-wm/mutter, and
    # PulseAudio's client library is media-libs/libpulse.
    assert not [a for a in atoms if "gnome-base/mutter" in a or a == "media-sound/pulseaudio"]
    # ::gentoo has granite 7 in SLOT 0, so an atom for granite 6 (GTK 3) must
    # exclude it or Portage picks the library without granite.pc.
    slot0 = [a for a in atoms if re.search(r"dev-libs/granite\b.*:0$", a)]
    assert set(slot0) <= {"<dev-libs/granite-7:0"}


def test_wingpanel_builds_against_the_mutter_that_gentoo_ships() -> None:
    # Release 8.0.4 stops at libmutter-16 (mutter 48). guppy has mutter 50, so
    # configure failed with "No supported mutter library found!" (probe run
    # 51712880820) and 12 packages that need wingpanel were dropped.
    pkg = OVERLAY / "x11-misc/wingpanel"
    patch = (pkg / "files/mutter-50.patch").read_text()
    for library in ("libmutter-17", "libmutter-18", "mutter-clutter-18"):
        assert re.search(rf"(?m)^\+.*dependency\('{library}'", patch), library
    ebuild = (pkg / "wingpanel-8.0.4.ebuild").read_text()
    # The release has no vapi for these, so it comes from a pinned upstream
    # commit that replaces the release's vapi/ directory.
    commit = re.search(r'(?m)^VAPI_COMMIT="(8bc5eeb8[0-9a-f]{32})"$', ebuild)
    assert commit
    assert "archive/${VAPI_COMMIT}.tar.gz -> ${PN}-vapi-8bc5eeb8.tar.gz" in ebuild
    assert re.search(
        r'cp -a "\$\{WORKDIR\}/wingpanel-\$\{VAPI_COMMIT\}/vapi" "\$\{S\}/vapi"', ebuild
    )
    assert re.search(
        r"(?m)^DIST wingpanel-vapi-8bc5eeb8\.tar\.gz \d+ BLAKE2B [0-9a-f]{128} "
        r"SHA256 [0-9a-f]{64} SHA512 [0-9a-f]{128}$",
        (pkg / "Manifest").read_text(),
    )
    depend = _depend("x11-misc/wingpanel", "wingpanel", "DEPEND").split()
    assert "<x11-wm/mutter-51" in depend


@pytest.mark.parametrize(
    ("name", "atom"),
    [
        ("wingpanel-indicator-datetime", "gui-libs/libhandy:1[vala]"),
        ("wingpanel-indicator-notifications", "gui-libs/libhandy:1[vala]"),
        ("wingpanel-indicator-session", "gui-libs/libhandy:1[vala]"),
        ("wingpanel-quick-settings", "gui-libs/libhandy:1[vala]"),
        ("wingpanel-quick-settings", "dev-libs/libportal[vala]"),
        ("switchboard", ">=gui-libs/libadwaita-1.4:1[vala]"),
        ("pantheon-agent-polkit", "gui-libs/libadwaita:1[vala]"),
        ("pantheon-agent-polkit", "app-crypt/gcr:4[vala]"),
        ("gala", "gui-libs/libhandy:1[vala]"),
        ("switchboard-plug-desktop", "media-libs/gexiv2:0[vala]"),
        ("switchboard-plug-desktop", "gui-libs/libadwaita:1[vala]"),
    ],
)
def test_vapi_from_a_default_on_use_flag_is_required(name: str, atom: str) -> None:
    # Neither Vala nor the project ships these vapi files.
    pkgdir = next(d for d, n, _ in CASES if n == name)
    assert atom in _depend(pkgdir, name, "DEPEND").split()


# What each release's meson files require and the probe could not see: it
# builds the set in one transaction, where another package can supply these,
# and it never configured the packages that were dropped with wingpanel.
@pytest.mark.parametrize(
    ("name", "variable", "atom"),
    [
        # wingpanel-interface/meson.build: dependency('gala', '>= 8.3.0')
        ("wingpanel", "DEPEND", ">=x11-wm/gala-8.3.0"),
        # protocol/meson.build: dependency('wayland-scanner')
        ("wingpanel", "BDEPEND", "dev-util/wayland-scanner"),
        # daemon/meson.build; Granite.Box in daemon/ is new in 7.7.0
        ("gala", "DEPEND", ">=dev-libs/granite-7.7.0:7"),
        ("gala", "DEPEND", "dev-libs/json-glib"),
        # protocol/meson.build: dependency('wayland-server')
        ("gala", "DEPEND", "dev-libs/wayland"),
        ("pantheon-agent-polkit", "DEPEND", ">=dev-libs/granite-7.7.0:7"),
        ("wingpanel-indicator-network", "DEPEND", "sys-auth/polkit"),
        # find_program('g-ir-compiler')
        ("granite", "BDEPEND", "dev-libs/gobject-introspection"),
        ("pantheon-wayland", "BDEPEND", "dev-libs/gobject-introspection"),
        # po/meson.build: i18n.gettext()
        ("granite", "BDEPEND", "sys-devel/gettext"),
    ],
)
def test_ebuild_declares_what_meson_requires(name: str, variable: str, atom: str) -> None:
    for pkgdir, _, version in (case for case in CASES if case[1] == name):
        text = (OVERLAY / pkgdir / f"{name}-{version}.ebuild").read_text()
        match = re.search(rf'(?m)^{variable}="(.*?)"', text, re.DOTALL)
        assert match and atom in match.group(1).split(), f"{name}-{version}: {atom}"


def test_ayatana_indicator_is_ported_to_wingpanel_8() -> None:
    # Release 2.0.3 ran cmake_src_configure without cmake_src_prepare (probe run
    # 51834605161), and also asks for wingpanel-2.0 and Canonical's
    # libindicator, which neither the overlay nor ::gentoo provides.
    pkg = OVERLAY / "x11-misc/wingpanel-indicator-ayatana"
    ebuild = (pkg / "wingpanel-indicator-ayatana-2.0.3.ebuild").read_text()
    assert re.search(r"(?m)^inherit [^\n]*\bmeson\b", ebuild)
    assert "cmake" not in ebuild
    patch = (pkg / "files/wingpanel-8.patch").read_text()
    added = [line[1:] for line in patch.splitlines() if line.startswith("+")]
    code = "\n".join(added)
    for dependency in ("wingpanel", "ayatana-indicator3-0.4"):
        assert f"dependency('{dependency}')" in code
    # Wingpanel 8 removed these.
    assert "Wingpanel.Widgets.Button" not in code
    assert "display_name:" not in code
    assert "libindicator/" not in code


def _ayatana_patched_lines() -> str:
    patch = OVERLAY / "x11-misc/wingpanel-indicator-ayatana/files/wingpanel-8.patch"
    lines = patch.read_text().splitlines()
    return "\n".join(line[1:] for line in lines if line.startswith("+"))


def test_ayatana_menu_items_keep_their_icons() -> None:
    # GTK 3's ModelButton hides its icon when text is also set (measured under
    # Xvfb, GTK 3.24.52), so the icon and caption must be the button's own child.
    code = _ayatana_patched_lines()
    assert not re.search(r"\.(icon|text)\s*=", code)
    assert "new Gtk.Image.from_pixbuf (image.pixbuf)" in code
    assert "model_button.get_child ().destroy ();" in code
    # An item inserted while the popover is open only gets show() on the button.
    assert "box.show_all ();" in code
    assert "caption.label = " in code


def test_ayatana_submenu_items_follow_label_and_state_changes() -> None:
    code = _ayatana_patched_lines()
    assert "sub_button.set_caption (" in code


def test_ayatana_back_button_is_styled_as_a_menu_item() -> None:
    # Wingpanel.Widgets.Button was flat; a plain Gtk.Button draws a frame.
    code = _ayatana_patched_lines()
    assert "back_style.add_class (Gtk.STYLE_CLASS_MENUITEM);" in code
    assert "back_style.remove_class (Gtk.STYLE_CLASS_BUTTON);" in code


def test_session_indicator_uses_the_accountsservice_vapi_it_ships() -> None:
    # Release 2.3.1 has vapi/accountsservice.vapi and passes --vapidir for it.
    depend = _depend(
        "x11-misc/wingpanel-indicator-session", "wingpanel-indicator-session", "DEPEND"
    ).split()
    assert "sys-apps/accountsservice" in depend
    assert "sys-apps/accountsservice[vala]" not in depend


PROBE = OVERLAY.parent / "scripts/probe-gentoo-overlay.sh"
# (overlay package, ::gentoo dependency) whose vapi exists only with USE=vala,
# a flag that is off by default. Neither Vala nor the project ships that vapi.
VALA_USE_DEPENDENCIES = [
    ("x11-wm/gala", "app-i18n/ibus"),
    ("x11-misc/wingpanel-indicator-datetime", "dev-libs/libical"),
    ("x11-misc/wingpanel-indicator-datetime", "gnome-extra/evolution-data-server"),
    ("x11-misc/wingpanel-quick-settings", "sys-apps/accountsservice"),
    ("x11-misc/switchboard-plug-datetime", "dev-libs/libical"),
    ("x11-misc/switchboard-plug-keyboard", "app-i18n/ibus"),
    ("x11-misc/switchboard-plug-locale", "app-i18n/ibus"),
    ("x11-misc/switchboard-plug-network", "net-misc/networkmanager"),
]


@pytest.mark.parametrize(("pkgdir", "dependency"), VALA_USE_DEPENDENCIES)
def test_vala_bindings_are_required_and_the_probe_enables_them(
    pkgdir: str, dependency: str
) -> None:
    # Without ibus[vala] gala stops with "Package `ibus-1.0' not found" (probe
    # run 51635578770).
    depend = _depend(pkgdir, pkgdir.split("/")[1], "DEPEND").split()
    assert f"{dependency}[vala]" in depend
    block = re.search(r"(?ms)^PANTHEON_GENTOO_USE=\($(.*?)^\)$", PROBE.read_text())
    assert block
    flags = {
        atom: rest
        for atom, *rest in (
            line.split() for line in re.findall(r'(?m)^\s*"([^"]+)"$', block.group(1))
        )
    }
    assert "vala" in flags.get(dependency, [])


PLUGS = sorted(n for _, n, _ in CASES if n.startswith("switchboard-plug-"))


@pytest.mark.parametrize("name", PLUGS)
def test_plug_builds_against_the_overlay_settings_host(name: str) -> None:
    # Every plug's meson.build asks for dependency('switchboard-3').
    assert "x11-misc/switchboard" in _depend(f"x11-misc/{name}", name, "DEPEND").split()


@pytest.mark.parametrize(
    ("name", "atom"),
    [
        # A plug aborts Switchboard when it reads a GSettings schema that is
        # not installed, so the package that ships the schema is a dependency.
        ("switchboard-plug-bluetooth", "x11-misc/wingpanel-indicator-bluetooth"),
        ("switchboard-plug-datetime", "x11-misc/wingpanel-indicator-datetime"),
        ("switchboard-plug-desktop", "x11-wm/gala"),
        ("switchboard-plug-desktop", "pantheon-base/dock"),
        ("switchboard-plug-desktop", "pantheon-base/settings-daemon"),
        ("switchboard-plug-desktop", "x11-misc/wingpanel"),
        ("switchboard-plug-datetime", "gnome-base/gsettings-desktop-schemas"),
        ("switchboard-plug-desktop", "gnome-base/gsettings-desktop-schemas"),
        ("switchboard-plug-keyboard", "gnome-base/gsettings-desktop-schemas"),
        ("switchboard-plug-locale", "gnome-base/gsettings-desktop-schemas"),
        ("switchboard-plug-mouse-touchpad", "gnome-base/gsettings-desktop-schemas"),
        ("switchboard-plug-network", "gnome-base/gsettings-desktop-schemas"),
        ("switchboard-plug-power", "gnome-base/gsettings-desktop-schemas"),
        ("switchboard-plug-sound", "gnome-base/gsettings-desktop-schemas"),
        ("switchboard-plug-display", "x11-wm/gala"),
        ("switchboard-plug-display", "gnome-base/gnome-settings-daemon"),
        ("switchboard-plug-keyboard", "pantheon-base/settings-daemon"),
        ("switchboard-plug-mouse-touchpad", "x11-wm/gala"),
        ("switchboard-plug-power", "x11-misc/wingpanel-indicator-power"),
        ("switchboard-plug-power", "pantheon-base/settings-daemon"),
        ("switchboard-plug-sound", "gnome-base/gnome-settings-daemon"),
    ],
)
def test_plug_pulls_in_the_schemas_it_reads(name: str, atom: str) -> None:
    assert atom in _depend(f"x11-misc/{name}", name, "RDEPEND").split()


@pytest.mark.parametrize(
    ("name", "atom"),
    [
        # A build does not notice a missing program or D-Bus service: the
        # button that needs it fails, or the section stays empty.
        # nm-connection-editor: VPN and advanced connection settings
        ("switchboard-plug-network", "gnome-extra/nm-applet"),
        # gkbd-keyboard-display: the keyboard map button
        ("switchboard-plug-keyboard", "gnome-base/libgnomekbd"),
        # net.hadess.PowerProfiles: the Power Mode choices
        ("switchboard-plug-power", "sys-power/power-profiles-daemon"),
        # org.freedesktop.thumbnails.Thumbnailer1: without it a wallpaper with
        # no cached thumbnail shows as a blank card
        ("switchboard-plug-desktop", "xfce-base/tumbler"),
    ],
)
def test_plug_pulls_in_the_programs_it_uses(name: str, atom: str) -> None:
    assert atom in _depend(f"x11-misc/{name}", name, "RDEPEND").split()


@pytest.mark.parametrize("name", ["keyboard", "locale", "sound"])
def test_plug_with_a_gschema_compiles_it(name: str) -> None:
    pkg = f"switchboard-plug-{name}"
    text = next((OVERLAY / "x11-misc" / pkg).glob("*.ebuild")).read_text()
    assert "pkg_postinst" in text and "gnome2_schemas_update" in text
