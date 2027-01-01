"""tunaOS#5149: the Pantheon image ships its shell, not only the compositor.

gurnard:pantheon run 46122173243 reached a user session whose picture was
wallpaper and a lone '+': wingpanel had no indicators (no
/usr/lib/<arch>/wingpanel) and the dock's pinned launchers had no .desktop.
"""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDICATORS = {
    f"io.elementary.panel.{name}"
    for name in (
        "bluetooth", "datetime", "keyboard", "network",
        "nightlight", "notifications", "power", "sound",
    )
}
# The apps behind the dock's default launchers (io.elementary.dock gschema)
# that Tideforge serves. Mail is not built; the others are flatpak stubs.
DOCK_APPS = {
    "pantheon-files",
    "io.elementary.tasks",
    "maya-calendar",
    "pantheon-photos",
}
# What elementary's pantheon-shell metapackage would pull in.
SHELL = {
    "gala",
    "io.elementary.dock",
    "io.elementary.notifications",
    "io.elementary.wingpanel",
    "pantheon-xsession-settings",
}


def required():
    cfg = tomllib.loads((ROOT / "tunaos.toml").read_text())
    return set(cfg["desktops"]["pantheon"]["packages"]["apt"]["required"])


def test_the_shell_and_every_wingpanel_indicator_are_installed():
    pkgs = required()
    assert SHELL <= pkgs, SHELL - pkgs
    assert "io.elementary.quick-settings" in pkgs
    assert INDICATORS <= pkgs, INDICATORS - pkgs


def test_every_default_dock_launcher_has_its_app():
    assert DOCK_APPS <= required(), DOCK_APPS - required()


def test_the_list_stays_a_list_of_unique_names():
    cfg = tomllib.loads((ROOT / "tunaos.toml").read_text())
    names = cfg["desktops"]["pantheon"]["packages"]["apt"]["required"]
    assert len(names) == len(set(names))


def test_the_flatpak_stub_apps_stay_out():
    """elementary's org.gnome.epiphany adds the system flatpak remote `appcenter`;
    the remote gate (verify-flatpak-remotes) allows flathub and tuna-os only (Build
    Gurnard 46146029995). appcenter, music and videos are stubs of the same kind."""
    assert not {"appcenter", "org.gnome.epiphany", "io.elementary.music", "io.elementary.videos"} & required()


def test_the_bluetooth_indicator_has_its_settings_schema():
    """The bluetooth indicator aborts wingpanel with a fatal GLib-GIO-ERROR
    unless io.elementary.bluetooth-daemon ships io.elementary.desktop.bluetooth
    (gurnard:pantheon run 46154695400)."""
    pkgs = required()
    assert "io.elementary.panel.bluetooth" not in pkgs or "io.elementary.bluetooth-daemon" in pkgs
