"""tunaOS#5976: the first boot must not enable units that the build disabled.

Installed grouper:kde images booted with failed units:
bootc-image-factory-build.service, systemd-networkd-wait-online.service and
speech-dispatcherd.service (image-installer run 50838111534). The build
disables or never enables them, but the first boot applies the presets. The apt
bases have no `disable *`, so every unit with an [Install] section is enabled;
on guppy, 90-systemd.preset enables networkd before `disable *`.

`systemctl --root=<extracted image> --preset-mode=enable-only preset-all` on the
published grouper, stingray and flounder images also enabled ssh.service and
bootc-fetch-apply-updates.timer.

Falsification: behavioural. The tests run the functions and the apt SSH branch
of 40-services.sh against a scratch root, then apply the presets with the real
`systemctl preset-all`. Remove a `tunaos_first_boot_disable` call, a shared
preset line or the mask, and the matching test fails.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVICES = ROOT / "build_scripts/40-services.sh"
SHARED = ROOT / "system_files/usr/lib/systemd/system-preset/50-tunaos.preset"

NETWORKD = (
    "systemd-networkd.service",
    "systemd-networkd.socket",
    "systemd-networkd-varlink.socket",
    "systemd-networkd-varlink-metrics.socket",
    "systemd-networkd-resolve-hook.socket",
    "systemd-networkd-wait-online.service",
)
SSH = ("ssh.service", "ssh.socket", "sshd.service", "sshd.socket")
FACTORY = ("bootc-image-factory-build.service", "bootc-image-factory-build.timer")

needs_systemctl = pytest.mark.skipif(shutil.which("systemctl") is None, reason="needs systemctl")


def function(name: str) -> str:
    match = re.search(rf"^{name}\(\) \{{\n.*?^\}}$", SERVICES.read_text(), re.M | re.S)
    assert match, f"{name} is not in 40-services.sh"
    return match.group(0)


def apt_ssh_and_speech() -> str:
    """The apt path from the ENABLE_SSHD test to the network manager."""
    text = SERVICES.read_text()
    apt = text[text.index('if [[ "${PKG_MGR:-}" == "apt" ]]; then') :]
    start = apt.index('if [[ "${ENABLE_SSHD:-0}" == "1" ]]; then')
    return apt[start : apt.index("tunaos_enable_network_manager", start)]


def build(tmp_path: Path, units: tuple[str, ...], body: str, **env: str) -> Path:
    """Run part of 40-services.sh against a scratch root with these units."""
    root = tmp_path / "root"
    system = root / "usr/lib/systemd/system"
    presets = root / "usr/lib/systemd/system-preset"
    system.mkdir(parents=True)
    presets.mkdir(parents=True)
    (root / "etc/systemd/system").mkdir(parents=True)
    for unit in units:
        (system / unit).write_text("[Unit]\nDescription=x\n[Install]\nWantedBy=multi-user.target\n")
    shutil.copy(SHARED, presets)
    script = "\n".join(
        (
            "set -euo pipefail",
            "systemctl() { :; }; safe_enable() { :; }; safe_disable() { :; }",
            "id() { :; }; chpasswd() { cat >/dev/null; }; tunaos_declare_liveuser_home() { :; }",
            "pkg_install() { return 1; }; tunaos_networkd_wired_profile() { :; }",
            function("tunaos_first_boot_disable"),
            function("tunaos_enable_network_manager"),
            body,
        )
    )
    subprocess.run(
        ["/bin/bash", "-c", script],
        check=True,
        capture_output=True,
        text=True,
        env=os.environ
        | {"TUNAOS_SYSTEMD_SYSTEM_DIR": str(system), "TUNAOS_SYSTEMD_PRESET_DIR": str(presets)}
        | env,
    )
    return root


def first_boot(root: Path, units: tuple[str, ...]) -> set[str]:
    """Apply the presets as the first boot does; return the enabled units."""
    subprocess.run(
        ["systemctl", f"--root={root}", "--preset-mode=enable-only", "preset-all"], check=True, capture_output=True
    )
    wants = root / "etc/systemd/system/multi-user.target.wants"
    return {p.name for p in wants.iterdir()} & set(units) if wants.exists() else set()


@needs_systemctl
def test_an_unnamed_unit_is_enabled_so_this_test_measures_the_presets(tmp_path):
    root = build(tmp_path, ("other.service",), ":")
    assert first_boot(root, ("other.service",)) == {"other.service"}


@needs_systemctl
@pytest.mark.parametrize("distro", ["", "enable systemd-networkd.service\nenable systemd-networkd-wait-online.service\n"])
def test_networkd_stays_off_where_networkmanager_has_the_links(tmp_path, distro):
    root = build(tmp_path, ("NetworkManager.service", *NETWORKD), "tunaos_enable_network_manager")
    (root / "usr/lib/systemd/system-preset/90-systemd.preset").write_text(distro)
    assert first_boot(root, NETWORKD) == set()


@needs_systemctl
def test_networkd_starts_where_it_is_the_network_manager(tmp_path):
    """sailfin and guppy:xfce have no NetworkManager (tunaOS#5286)."""
    root = build(tmp_path, NETWORKD, "tunaos_enable_network_manager")
    assert "systemd-networkd.service" in first_boot(root, NETWORKD)


@needs_systemctl
def test_ssh_and_speech_dispatcher_stay_off_on_the_apt_bases(tmp_path):
    units = (*SSH, "speech-dispatcherd.service")
    root = build(tmp_path, units, apt_ssh_and_speech(), ENABLE_SSHD="0")
    assert first_boot(root, units) == set()


@needs_systemctl
def test_a_development_image_keeps_ssh(tmp_path):
    root = build(tmp_path, SSH, apt_ssh_and_speech(), ENABLE_SSHD="1")
    assert "ssh.service" in first_boot(root, SSH)


@needs_systemctl
def test_the_redfin_image_factory_stays_off(tmp_path):
    root = build(tmp_path, FACTORY, ":")
    assert first_boot(root, FACTORY) == set()


def test_every_base_masks_the_bootc_update_timer() -> None:
    """The mask must come before the first branch that ends in `exit 0`."""
    lines = [line for line in SERVICES.read_text().splitlines() if not line.lstrip().startswith("#")]
    mask = next(i for i, line in enumerate(lines) if "mask bootc-fetch-apply-updates.timer" in line)
    assert mask < next(i for i, line in enumerate(lines) if line.strip() == "exit 0")
