"""tunaOS#5979: icefish KDE, COSMIC and niri showed the upstream wallpaper.

icefish-base.nix offers the wallpaper to the desktop modules, but only
Pantheon's used it. Each of these modules must set it, for the session and for
the greeter.

Falsification: static -- on the unfixed tree kde.nix, cosmic.nix and niri.nix
do not name the wallpaper, and pantheon.nix leaves the greeter's background
grey: every case goes red. The VM test reads what each desktop really uses.
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DESKTOPS = ROOT / "icefish/modules/desktops"


@pytest.mark.parametrize("desktop, session, greeter", [
    ("kde", 'cp --remove-destination ${config.icefish.wallpaper} "$image"',
     "background=${config.icefish.wallpaper}"),
    ("cosmic", 'source: Path("${wallpaper}")',
     "cp ${config.icefish.wallpaper} res/background.jpg"),
    ("niri", "environment.TUNAOS_WALLPAPER = wallpaper;", "path = config.icefish.wallpaper;"),
    ("pantheon", "picture-uri='file://${wallpaper}'",
     'system_background.set_file (File.new_for_path ("${wallpaper}")'),
])
def test_session_and_greeter_get_the_wallpaper(desktop, session, greeter):
    module = (DESKTOPS / f"{desktop}.nix").read_text()
    assert session in module
    assert greeter in module


def test_paths_saved_in_the_home_directory_survive_an_update():
    """Plasma, cosmic-bg and DMS save the path; a store path is gone in the next image."""
    kde = (DESKTOPS / "kde.nix").read_text()
    assert "--replace-fail /usr/share/wallpapers/ /run/current-system/sw/share/wallpapers/" in kde
    cosmic = (DESKTOPS / "cosmic.nix").read_text()
    assert 'wallpaper = "/run/current-system/sw/share/backgrounds/' in cosmic
    niri = (DESKTOPS / "niri.nix").read_text()
    assert 'wallpaper = "/run/current-system/sw/share/backgrounds/' in niri


@pytest.mark.parametrize("desktop", ["kde", "cosmic", "niri"])
def test_the_vm_test_checks_the_running_session(desktop):
    vm = (ROOT / "icefish/tests/install-boot.nix").read_text()
    checks = vm[vm.index("wallpaperChecks = {"):vm.index("name = \"${brand.id}-${flavor}-install-boot\"")]
    assert f"    {desktop} = [" in checks
    assert "wallpaperChecks.${flavor}" in vm


def test_the_vm_test_asserts_the_wallpaper_row_of_verify_branding():
    """A report that nothing asserts cannot catch an image without the wallpaper."""
    vm = (ROOT / "icefish/tests/install-boot.nix").read_text()
    # nixfmt decides how the list wraps, so compare without the line breaks.
    assert 'elem flavor [ "kde" "cosmic" "niri" "pantheon" ]' in " ".join(vm.split())
    assert 't.assertIn("ok: TunaOS wallpaper present", branding)' in vm
    # The line the VM test looks for is the one the shared checker prints.
    checker = (ROOT / "build_scripts/checks/verify-branding.sh").read_text()
    assert 'pass "TunaOS wallpaper present"' in checker
