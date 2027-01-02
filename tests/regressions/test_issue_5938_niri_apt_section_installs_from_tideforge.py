"""niri on Debian trixie installs a compositor, from Tideforge (#5938, #915).

The first flounder:niri was published with no compositor: niri had no apt
section, so the installer installed nothing and the build passed. Trixie has
niri and xwayland-satellite only from Tideforge, and no DankMaterialShell, so
the shell is the waybar session of /usr/share/niri/config.kdl.

Falsification: on the tree before the fix niri has no packages.apt section.
"""
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KDL = ROOT / "system_files/usr/share/niri/config.kdl"
# The package of each program whose package has another name.
PROVIDER = {"swaync": "sway-notification-center", "nm-applet": "network-manager-gnome",
            "wl-paste": "wl-clipboard", "wpctl": "wireplumber"}
CHECK = ROOT / "build_scripts/checks/verify-desktop-experience.sh"
HOOK = ROOT / "build_scripts/desktop/niri-system-config.sh"
# ID and VERSION_ID of a built image: 90-image-info.sh replaces NAME and
# VERSION_CODENAME with the fish names, and gives sid VERSION_ID="1".
TRIXIE = 'ID=debian\nVERSION_ID="13"\nVERSION_CODENAME="Platichthys flesus"\n'
SID = 'ID=debian\nVERSION_ID="1"\n'
OTHERS = [SID, 'ID=fedora\nVERSION_ID=43\n', 'ID=ubuntu\nVERSION_ID="13"\n', ""]
WAYBAR_SHELL = ("waybar", "swaync", "swaybg", "nm-applet")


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


def shell_check(tmp_path, os_release, programs):
    """Run require_niri_shell of the contract with only these programs on PATH."""
    body = re.search(r"^require_niri_shell\(\) \{.*?^\}", CHECK.read_text(), re.M | re.S).group(0)
    (tmp_path / "bin").mkdir()
    for name in programs:
        (tmp_path / "bin" / name).write_text("#!/bin/sh\n")
        (tmp_path / "bin" / name).chmod(0o755)
    (tmp_path / "os-release").write_text(os_release)
    script = f"""set -euo pipefail
require_command() {{ command -v "$1" >/dev/null || {{ echo "missing $1"; exit 1; }}; }}
{body}
PATH="{tmp_path}/bin" require_niri_shell
"""
    env = {"PATH": "/usr/bin:/bin", "TUNAOS_OS_RELEASE": str(tmp_path / "os-release")}
    # grep stays reachable while PATH is narrowed.
    (tmp_path / "bin/grep").symlink_to("/usr/bin/grep")
    return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)


def test_the_niri_contract_uses_the_shell_check():
    case = re.search(r"^niri\)\n(.*?)^\t;;", CHECK.read_text(), re.M | re.S).group(1)
    assert "require_niri_shell" in case


def test_trixie_without_dms_needs_the_waybar_shell(tmp_path):
    assert shell_check(tmp_path, TRIXIE, WAYBAR_SHELL).returncode == 0


@pytest.mark.parametrize("missing", WAYBAR_SHELL)
def test_trixie_without_dms_needs_every_program_of_the_waybar_shell(tmp_path, missing):
    result = shell_check(tmp_path, TRIXIE, [p for p in WAYBAR_SHELL if p != missing])
    assert result.returncode != 0 and f"missing {missing}" in result.stdout


@pytest.mark.parametrize("os_release", OTHERS)
def test_every_other_niri_image_still_needs_dms(tmp_path, os_release):
    result = shell_check(tmp_path, os_release, WAYBAR_SHELL)
    assert result.returncode != 0 and "missing dms" in result.stdout


@pytest.mark.parametrize("os_release, kept", [(TRIXIE, False), (SID, True)])
def test_only_trixie_drops_the_second_bar_and_notification_daemon(tmp_path, os_release, kept):
    # trixie's waybar and sway-notification-center enable their user units, and
    # config.kdl starts both programs too.
    wants = tmp_path / "etc/systemd/user/graphical-session.target.wants"
    wants.mkdir(parents=True)
    for unit in ("waybar.service", "swaync.service", "other.service"):
        (wants / unit).symlink_to(f"/usr/lib/systemd/user/{unit}")
    (tmp_path / "etc/os-release").write_text(os_release)
    (tmp_path / "usr/share/niri").mkdir(parents=True)
    (tmp_path / "usr/share/niri/config.kdl").write_text(KDL.read_text())
    subprocess.run(["bash", "-euc", f'source "{HOOK}"'], check=True,
                   env={"PATH": "/usr/bin:/bin", "TUNAOS_SYSROOT": str(tmp_path)})
    left = {unit.name for unit in wants.iterdir()}
    assert left == {"other.service"} | ({"waybar.service", "swaync.service"} if kept else set())


def test_flounder_declares_a_held_niri_flavor():
    variants = tomllib.loads((ROOT / "tunaos.toml").read_text())["variants"]
    (niri,) = [f for f in variants["flounder"]["flavors"] if f["id"] == "niri"]
    assert niri["promotion_hold"] and niri["build_image"] and niri["platforms"] == ["linux/amd64"]
    assert not (niri["build_iso"] or niri["build_qcow2"] or niri["luks_e2e"])
    assert not [f for f in variants["flounder-sid"]["flavors"] if f["id"] == "niri"]
