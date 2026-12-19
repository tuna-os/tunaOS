"""tunaOS#5388: sailfin:xfce had no AT-SPI bus and a broken panel plugin.

The image-installer proof run 47130832645 (sailfin:xfce) reached the live
installer. Then the harness could not read it: "org.a11y.Bus ... The name is
not activatable" on each poll. xfce4-panel also showed "Plugin
power-manager-plugin could not be loaded" over the installer. Measured in
ghcr.io/tuna-os/sailfin:xfce (sha256:61010268d09d): rpm has libatspi0 and
typelib-1_0-Atspi-2_0 but no at-spi2-core. xfce4-power-manager is installed,
but /usr/lib64/xfce4/panel/plugins has no power plugin, and the panel layout
of xfce4-panel-branding-openSUSE names power-manager-plugin.

On openSUSE Tumbleweed (zypper info, 2026-12-03), orca requires only
typelib(Atspi) and typelib(Spiel), and the bus daemon is at-spi2-core. The
panel plugin is the separate package xfce4-power-manager-plugin. Neither
patterns-xfce-xfce nor patterns-xfce-xfce_basis requires either one.

The test holds that the XFCE zypper policy, as resolved for an openSUSE build
and as projected into manifests/desktops/xfce.yaml (the file
install-desktop.sh reads), names both packages.

Falsification: behavioural. test_the_check_fails_without_them deletes the two
packages from a copy of the live policy and shows that the same check reports
them missing. Remove either entry from [desktops.xfce.packages.zypper] in
tunaos.toml and test_openSUSE_xfce_installs_them fails.
"""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages

# What each package gives the live session and the installed desktop.
NEEDED = {
    "at-spi2-core": "the org.a11y.Bus service that orca and the e2e harness use",
    "xfce4-power-manager-plugin": "the power-manager-plugin that openSUSE's panel layout names",
}


def policy():
    document = tunaos_config.load()
    return {key: document[key] for key in ("package_groups", "desktops")}


def resolved_zypper(document):
    selected = tunaos_packages.resolve(document, "xfce", manager="zypper", os_id="opensuse-tumbleweed")
    assert selected["family"] == "zypper"
    assert selected["display_manager"] == "lightdm"
    return selected["sections"][-1][1]["required"]


def projected_zypper(document):
    outputs = tunaos_packages.desktop_outputs(document)
    section = json.loads(outputs["manifests/desktops/xfce.yaml"])["packages"]["zypper"]
    return section["packages"] if isinstance(section, dict) else section


def missing(document):
    return sorted(
        f"{where}: {package}"
        for where, packages in (("resolved", resolved_zypper(document)), ("projected", projected_zypper(document)))
        for package in NEEDED
        if package not in packages
    )


def test_openSUSE_xfce_installs_them():
    assert missing(policy()) == [], NEEDED


def test_the_check_fails_without_them():
    document = copy.deepcopy(policy())
    zypper = document["desktops"]["xfce"]["packages"]["zypper"]
    zypper["required"] = [p for p in zypper["required"] if p not in NEEDED]
    assert missing(document) == sorted(f"{w}: {p}" for w in ("projected", "resolved") for p in NEEDED)

