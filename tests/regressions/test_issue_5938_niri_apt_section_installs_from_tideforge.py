"""niri on Debian trixie installs a compositor, from Tideforge (#5938, #915).

The first flounder:niri was published with no compositor: niri had no apt
section, so the installer installed nothing and the build passed. Trixie has
niri and xwayland-satellite only from Tideforge, and no DankMaterialShell, so
the shell is the waybar session of /usr/share/niri/config.kdl.

Falsification: on the tree before the fix niri has no packages.apt section.
"""
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KDL = ROOT / "system_files/usr/share/niri/config.kdl"
# The package of each program whose package has another name.
PROVIDER = {"swaync": "sway-notification-center", "nm-applet": "network-manager-gnome",
            "wl-paste": "wl-clipboard", "wpctl": "wireplumber"}


def apt():
    config = tomllib.loads((ROOT / "tunaos.toml").read_text())
    return config["desktops"]["niri"]["packages"]["apt"]


def test_niri_and_xwayland_satellite_come_from_tideforge_trixie():
    assert {"niri", "xwayland-satellite"} <= set(apt()["required"])
    (repo,) = apt()["repos"]
    assert repo["uri"] == "https://repo.tunaos.org/tideforge/debian-trixie/"
    assert repo["keyring_url"] == repo["uri"] + "tideforge.gpg"
    assert repo["condition"] == "debian-trixie"


def test_every_program_of_the_shipped_config_is_installed():
    lines = [line for line in KDL.read_text().splitlines() if not line.lstrip().startswith("//")]
    text = "\n".join(lines)
    programs = set(re.findall(r'spawn(?:-at-startup)? "([^"]+)"', text))
    programs |= {p for p in re.findall(r'spawn-sh "(\w+)', text) if p != "pkill"}
    assert {"waybar", "alacritty", "wpctl"} <= programs
    assert {PROVIDER.get(p, p) for p in programs} <= set(apt()["required"])
