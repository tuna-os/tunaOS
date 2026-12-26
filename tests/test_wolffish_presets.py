"""tunaOS#5479: a wolffish first boot enables only what the image means to.

Wolfi ships no `disable *` preset, so `systemctl preset-all` enabled every unit
with an [Install] section (about 100 links in wolffish:tuna). The unit names
below come from the packages of the six wolffish desktops (wolfi-packages
sha256:9656c737 and packages.wolfi.dev, 2026-12-26).

The tests apply the shipped preset files with the real `systemctl preset-all`.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "system_files/usr/lib/systemd/system-preset"
WOLFFISH = ROOT / "system_files_overrides/wolffish/usr/lib/systemd/system-preset"
INSTALL_DESKTOP = ROOT / "build_scripts/desktop/install-desktop.sh"

# The lines of Wolfi's 90-systemd.preset that these tests touch.
WOLFI_90 = "enable getty@.service\nenable systemd-timesyncd.service\nenable systemd-resolved.service\n"

# Units the build enables, or that the desktop needs from the first boot.
WANTED = [
    "NetworkManager.service",
    "NetworkManager-wait-online.service",
    "systemd-resolved.service",
    "bluetooth.service",
    "tailscaled.service",
    "fwupd.service",
    "dconf-update.service",
    "uupd.timer",
    "tunaos-base-contract.service",
    "tunaos-desktop-contract.service",
    "tunaos-branding-contract.service",
    "tunaos-live-ready.service",
    "tunaos-software-gl-detect.service",
    "tunaos-var-home-restorecon.service",
    "flatpak-preinstall.service",
    "ublue-system-setup.service",
    # polkit's password helper is socket-activated: off means no prompt works.
    "polkit-agent-helper.socket",
    "accounts-daemon.service",
    "power-profiles-daemon.service",
    "udisks2.service",
    "upower.service",
    "uuidd.socket",
    "fstrim.timer",
    "ostree-remount.service",
    # Wolfi's own preset.
    "systemd-timesyncd.service",
]
UNWANTED = [
    "avahi-daemon.service",
    "bluetooth-mesh.service",
    "bootc-fetch-apply-updates.timer",
    "bootc-image-factory-build.service",
    "bootc-image-factory-build.timer",
    "podman-auto-update.timer",
    "podman-restart.service",
    "podman.socket",
    "systemd-oomd.service",
    "systemd-networkd.service",
    "systemd-pcrlock-make-policy.service",
    "sshd.service",
    "a-unit-nobody-listed.service",
]
DISPLAY_MANAGERS = ["gdm.service", "sddm.service", "cosmic-greeter.service", "greetd.service"]


def greetd_block() -> str:
    text = INSTALL_DESKTOP.read_text(encoding="utf-8")
    start = text.index("\t# wolffish greetd preset (tunaOS#5479)")
    return text[start : text.index("\n\tfi\n", start) + len("\n\tfi\n")]


def first_boot(tmp_path: Path, display_managers: list[str], dm: str, os_id: str = "apk") -> set[str]:
    root = tmp_path / "root"
    system = root / "usr/lib/systemd/system"
    presets = root / "usr/lib/systemd/system-preset"
    for directory in (system, presets, root / "etc/systemd/system"):
        directory.mkdir(parents=True)
    for unit in WANTED + UNWANTED + display_managers:
        (system / unit).write_text("[Unit]\nDescription=x\n[Install]\nWantedBy=multi-user.target\n")
    for source in [*SHARED.glob("*.preset"), *WOLFFISH.glob("*.preset")]:
        (presets / source.name).write_text(source.read_text(encoding="utf-8"))
    (presets / "90-systemd.preset").write_text(WOLFI_90)
    env = os.environ | {"_TD_OS": os_id, "_TD_DM": dm, "TUNAOS_SYSTEMD_PRESET_DIR": str(presets)}
    subprocess.run(["bash", "-euc", greetd_block()], check=True, env=env)
    subprocess.run(
        ["systemctl", f"--root={root}", "--preset-mode=full", "preset-all"], check=True, capture_output=True
    )
    return {link.name for link in (root / "etc/systemd/system").glob("*.wants/*")}


@pytest.mark.parametrize("dm", ["gdm.service", "sddm.service"])
def test_first_boot_enables_only_the_intended_units(tmp_path, dm):
    enabled = first_boot(tmp_path, [dm], dm.removesuffix(".service"))
    assert enabled == {*WANTED, dm}


def test_greetd_stays_on_where_it_is_the_display_manager(tmp_path):
    """wolffish:xfce and wolffish:niri."""
    assert first_boot(tmp_path, ["greetd.service"], "greetd") == {*WANTED, "greetd.service"}


def test_cosmic_keeps_one_display_manager(tmp_path):
    enabled = first_boot(tmp_path, ["cosmic-greeter.service", "greetd.service"], "cosmic-greeter")
    assert enabled & set(DISPLAY_MANAGERS) == {"cosmic-greeter.service"}


def test_the_greetd_preset_is_written_on_wolffish_only(tmp_path):
    first_boot(tmp_path, ["greetd.service"], "greetd", os_id="pacman")
    assert not list((tmp_path / "root/usr/lib/systemd/system-preset").glob("40-*"))
