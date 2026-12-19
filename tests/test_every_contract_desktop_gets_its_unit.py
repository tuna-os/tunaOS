"""Every desktop with a runtime contract must get the unit that runs it.

marlin:pantheon (run 47480398880) built, signed and passed its static desktop
contract, then failed the boot Gate: install-desktop.sh wrote
tunaos-desktop-contract.service only for the desktops it listed, and pantheon
was not among them. The Gate waited 15 minutes for TUNAOS_DESKTOP_CONTRACT_OK
from a unit that did not exist. The checker's own usage line is the list of
desktops it can judge; the installer must give each one its unit.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def contract_desktops() -> set[str]:
    usage = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text()
    match = re.search(r"usage: verify-desktop-experience\.sh <([a-z|]+)>", usage)
    assert match, "verify-desktop-experience.sh no longer states its desktops"
    return set(match.group(1).split("|"))


def unit_desktops() -> set[str]:
    script = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    head, _, _ = script.partition("cat >/usr/lib/systemd/system/tunaos-desktop-contract.service")
    guard = [line for line in head.splitlines() if line.startswith("if [[ \"${_TD_DESKTOP}\" == ")][-1]
    return set(re.findall(r'"\$\{_TD_DESKTOP\}" == ([a-z]+)', guard))


def test_the_installer_gives_every_contract_desktop_its_unit():
    assert contract_desktops() - unit_desktops() == set()


def test_pantheon_is_one_of_them():
    assert {"pantheon", "gnome", "kde"} <= unit_desktops()
