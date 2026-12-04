"""Wolffish presets restore `disable *` on Wolfi (tunaOS#5479)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "system_files_overrides/wolffish/usr/lib/systemd/system-preset"


def verbs(name: str) -> dict[str, str]:
    out = {}
    for line in (DIR / name).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            verb, _, unit = line.partition(" ")
            out[unit.strip()] = verb
    return out


def test_catch_all_sorts_after_wolfis_90_systemd_preset() -> None:
    assert (DIR / "99-tunaos-wolffish-default.preset").is_file()
    assert verbs("99-tunaos-wolffish-default.preset") == {"*": "disable"}


def test_enables_sort_before_wolfis_90_systemd_preset() -> None:
    assert (DIR / "50-tunaos-wolffish.preset").is_file()


def test_units_the_build_enables_are_named() -> None:
    v = verbs("50-tunaos-wolffish.preset")
    for unit in (
        "NetworkManager.service",
        "NetworkManager-wait-online.service",
        "systemd-resolved.service",
        "gdm.service",
        "uupd.timer",
        "cosmic-greeter.service",
    ):
        assert v.get(unit) == "enable", unit


def test_unwanted_units_stay_off() -> None:
    v = verbs("50-tunaos-wolffish.preset")
    for unit in (
        "bootc-fetch-apply-updates.timer",
        "bootc-image-factory-build.service",
        "bootc-image-factory-build.timer",
        "systemd-oomd.service",
        "systemd-timesyncd.service",
        "sshd.service",
        "greetd.service",
        "systemd-networkd-varlink.socket",
    ):
        assert v.get(unit) == "disable", unit


def test_containerfile_installs_them() -> None:
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    assert "92-variant-customizations.sh" in text
