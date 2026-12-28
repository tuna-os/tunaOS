"""tunaOS#5408: an image that enables systemd-networkd also has systemd-resolved.

sailfin (openSUSE Tumbleweed) enabled systemd-networkd in 40-services.sh and
never installed systemd-resolved, which Tumbleweed ships as a package of its
own. networkd took the DHCP lease and nothing published its DNS server, so
`bootc switch` in stage 7 looked up ghcr.io on Go's fallback [::1]:53 and got
"connection refused" (image-installer runs 47227757826 sailfin:niri,
47227738006 sailfin:xfce, 47227748687 sailfin:kde, both lanes). The published
image had the networkd enable link and no systemd-resolved.service. The
resolved helper saw no unit and returned 0 without a message.

These tests run the two helpers from 40-services.sh on the zypper path, with a
fake package manager that installs only the packages named.

Falsification: on the unfixed 40-services.sh, zypper installs only
systemd-network, and a networkd image without resolved builds without error.
Both tests fail.
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/40-services.sh"

# What each Tumbleweed package puts in /usr/lib/systemd/system.
PACKAGES = {
    "systemd-network": ["systemd-networkd.service"],
    "systemd-networkd": ["systemd-networkd.service"],
    "systemd-resolved": ["systemd-resolved.service"],
}


def function(name):
    """The text of one shell function in 40-services.sh."""
    lines = SCRIPT.read_text().splitlines()
    start = lines.index(f"{name}() {{")
    end = lines.index("}", start)
    return "\n".join(lines[start : end + 1])


def run_helpers(tmp_path, units=(), install=True):
    """Run tunaos_enable_network_manager then tunaos_enable_systemd_resolved,
    as the pacman/zypper/emerge branch does, against a fake system."""
    unit_dir = tmp_path / "usr/lib/systemd/system"
    unit_dir.mkdir(parents=True)
    for unit in units:
        (unit_dir / unit).write_text("[Service]\nPrivateTmp=yes\n")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "systemctl").write_text("#!/bin/sh\nexit 0\n")
    (bindir / "systemctl").chmod(0o755)
    installs = "\n".join(
        f'\t\t{pkg}) {" ; ".join(f"touch {unit_dir}/{u}" for u in made)} ;;' for pkg, made in PACKAGES.items()
    )
    stub = f"""
pkg_install() {{
	echo "$@" >>{tmp_path}/installed
	{"" if install else "return 0"}
	for p in "$@"; do
		case "$p" in
{installs}
		esac
	done
}}
tunaos_networkd_wired_profile() {{ :; }}
"""
    script = "\n".join(
        [
            "set -e",
            stub,
            function("tunaos_first_boot_disable"),
            function("tunaos_enable_network_manager"),
            function("tunaos_enable_systemd_resolved"),
            "tunaos_enable_network_manager",
            "tunaos_enable_systemd_resolved",
        ]
    )
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin",
        "PKG_MGR": "zypper",
        "TUNAOS_SYSTEMD_SYSTEM_DIR": str(unit_dir),
        "TUNAOS_SYSTEMD_PRESET_DIR": str(tmp_path / "usr/lib/systemd/system-preset"),
        "TUNAOS_TMPFILES_DIR": str(tmp_path / "usr/lib/tmpfiles.d"),
    }
    proc = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
    return proc, unit_dir


def test_zypper_installs_resolved_with_networkd(tmp_path):
    proc, unit_dir = run_helpers(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert (unit_dir / "systemd-networkd.service").exists()
    assert (unit_dir / "systemd-resolved.service").exists()
    # And the stub symlink rule is written next to the enable.
    rules = "".join(p.read_text() for p in (tmp_path / "usr/lib/tmpfiles.d").glob("*.conf"))
    assert "/etc/resolv.conf" in rules and "stub-resolv.conf" in rules


def test_networkd_without_resolved_fails_the_build(tmp_path):
    # A base that already ships networkd and has no resolved package.
    proc, _ = run_helpers(tmp_path, units=["systemd-networkd.service"], install=False)
    assert proc.returncode != 0


def test_network_manager_without_resolved_still_builds(tmp_path):
    # NetworkManager writes /etc/resolv.conf itself; resolved stays optional.
    proc, _ = run_helpers(tmp_path, units=["NetworkManager.service"], install=False)
    assert proc.returncode == 0, proc.stderr


def test_containerfile_writes_no_resolv_rule_of_its_own():
    # The rule belongs next to the resolved enable. A rule written without it
    # points /etc/resolv.conf at a stub that nothing writes.
    text = (ROOT / "Containerfile.opensuse").read_text()
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert "/etc/resolv.conf" not in code
