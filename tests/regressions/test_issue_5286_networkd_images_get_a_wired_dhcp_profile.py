"""tunaOS#5286: an image that falls back to systemd-networkd gets a wired DHCP profile.

guppy:xfce has no NetworkManager (KDE and GNOME pull it in, XFCE does not), so
`tunaos_enable_network_manager` in build_scripts/40-services.sh enabled
systemd-networkd. systemd ships no .network file for a plain NIC (only the
80-* container/VM/Wi-Fi profiles and 89-ethernet.network.example), so networkd
configured nothing. The live boot had sshd on 0.0.0.0:22, an empty `# ipv4:`
line and passed "a network manager is active"; ssh got "Connection timed out
during banner exchange" in both lanes of image-installer run 46703632252,
while guppy:kde and guppy:gnome of the same run had 10.0.2.15.

These tests run the real shell functions against a fake unit and network
tree that has the file set measured in ghcr.io/tuna-os/guppy:xfce.

Falsification: behavioural. On the unfixed 40-services.sh the networkd branch
only runs `systemctl enable`, so no profile is written and
test_networkd_fallback_writes_a_wired_dhcp_profile fails; the profile helper
does not exist, so the other two fail as well.
"""

import configparser
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/40-services.sh"

# The upstream files that guppy:xfce has in /usr/lib/systemd/network: none of
# them matches a wired NIC.
UPSTREAM = (
    "80-6rd-tunnel.network",
    "80-container-host0.network",
    "80-container-ve.network",
    "80-container-vz.network",
    "80-namespace-ns.network",
    "80-vm-vt.network",
    "80-wifi-adhoc.network",
    "89-ethernet.network.example",
    "99-default.link",
)


def function(name):
    """The text of one shell function of 40-services.sh."""
    lines = SCRIPT.read_text().splitlines()
    start = lines.index(f"{name}() {{")
    end = next(i for i in range(start, len(lines)) if lines[i] == "}")
    return "\n".join(lines[start : end + 1])


def fake_tree(tmp_path, units, network_files):
    units_dir = tmp_path / "units"
    lib = tmp_path / "lib-network"
    etc = tmp_path / "etc-network"
    for d in (units_dir, lib, etc):
        d.mkdir()
    for unit in units:
        (units_dir / unit).write_text("[Unit]\n")
    for name in network_files:
        (lib / name).write_text("[Match]\nName=placeholder\n")
    return units_dir, lib, etc


def run_enable(tmp_path, units, network_files):
    """Run tunaos_enable_network_manager with its paths pointed at a fake tree."""
    units_dir, lib, etc = fake_tree(tmp_path, units, network_files)
    body = "\n".join(
        function(name)
        for name in ("tunaos_networkd_wired_profile", "tunaos_first_boot_disable", "tunaos_enable_network_manager")
    )
    body = (
        body.replace("/usr/lib/systemd/system/", f"{units_dir}/")
        .replace("/usr/lib/systemd/network", str(lib))
        .replace("/etc/systemd/network", str(etc))
    )
    enabled = tmp_path / "enabled"
    script = (
        "set -euo pipefail\n"
        f'systemctl() {{ echo "$*" >> {enabled}; }}\n'
        "pkg_install() { return 1; }\n"
        f"{body}\n"
        "tunaos_enable_network_manager\n"
    )
    # The unit directory is a variable in the function (tunaOS#5408).
    env = dict(os.environ, TUNAOS_SYSTEMD_SYSTEM_DIR=str(units_dir), TUNAOS_SYSTEMD_PRESET_DIR=str(tmp_path / "presets"))
    subprocess.run(["/bin/bash", "-c", script], check=True, capture_output=True, text=True, env=env)
    return lib, enabled.read_text().split("\n") if enabled.exists() else []


def read_profile(path):
    parser = configparser.ConfigParser(strict=False)
    parser.optionxform = str
    parser.read_string(path.read_text())
    return parser


def test_networkd_fallback_writes_a_wired_dhcp_profile(tmp_path):
    lib, enabled = run_enable(tmp_path, ["systemd-networkd.service"], UPSTREAM)
    assert "enable systemd-networkd.service" in enabled
    profiles = [p for p in lib.glob("*.network") if not p.name.startswith("80-")]
    assert len(profiles) == 1, f"no wired profile next to {sorted(p.name for p in lib.iterdir())}"
    profile = read_profile(profiles[0])
    assert profile["Match"]["Type"] == "ether"
    assert profile["Match"]["Kind"] == "!*"
    assert profile["Network"]["DHCP"] == "yes"


def test_a_base_with_its_own_wired_profile_keeps_it(tmp_path):
    # openSUSE ships /usr/lib/systemd/network/20-wired.network.
    lib, _ = run_enable(
        tmp_path, ["systemd-networkd.service"], (*UPSTREAM, "20-wired.network")
    )
    names = sorted(p.name for p in lib.glob("*.network") if not p.name.startswith("80-"))
    assert names == ["20-wired.network"]


def test_networkmanager_images_get_no_networkd_profile(tmp_path):
    lib, enabled = run_enable(
        tmp_path, ["NetworkManager.service", "systemd-networkd.service"], UPSTREAM
    )
    assert "enable NetworkManager.service" in enabled
    assert not [p for p in lib.glob("*.network") if not p.name.startswith("80-")]
