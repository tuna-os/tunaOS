"""Icefish XFCE session and the GDM and LightDM login screens carry the brand (#6053).

NixOS's defaults are xfdesktop's stock backdrop, a snowflake logo on GDM
(gdm's org.gnome.login-screen override) and a LightDM background with the NixOS
logo in it. These tests read the modules; the pictures of a Build Icefish run
are the proof of the pixels.
"""
from __future__ import annotations

import re
from pathlib import Path

ICEFISH = Path(__file__).resolve().parents[1] / "icefish"


def code(name: str) -> str:
    """A module without its comment lines: a comment sets nothing."""
    lines = (ICEFISH / name).read_text().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("#"))


def test_xfdesktop_is_built_with_the_brand_wallpaper_as_its_default():
    xfce = code("modules/desktops/xfce.nix")
    assert re.search(
        r"--with-default-backdrop-filename=\$\{config\.icefish\.wallpaper\}", xfce)
    # The stock xfdesktop must leave the system path, and the built one enter it.
    assert re.search(r"environment\.xfce\.excludePackages = \[ pkgs\.xfdesktop \]", xfce)
    assert re.search(r"environment\.systemPackages[^;]*\bxfdesktop\b", xfce, re.DOTALL)


def test_the_lightdm_login_screen_draws_the_brand_wallpaper():
    assert re.search(
        r"lightdm\.background = config\.icefish\.wallpaper;",
        code("modules/desktops/xfce.nix"))


def test_the_gdm_login_screen_draws_the_brand_logo():
    gnome = code("modules/desktops/gnome.nix")
    assert re.search(r"programs\.dconf\.profiles\.gdm\.databases = lib\.mkBefore", gnome)
    assert re.search(r'"org/gnome/login-screen"\.logo = "\$\{[^}]*assets\.logo\}"', gnome)
    # tuna has GDM too, and takes the logo from here.
    assert "./gnome.nix" in code("modules/desktops/tuna.nix")


def test_the_vm_test_checks_the_xfce_wallpaper():
    test = code("tests/install-boot.nix")
    checks = test[test.index("wallpaperChecks = {"):test.index("testScript")]
    assert re.search(r"^\s+xfce = \[", checks, re.MULTILINE)
