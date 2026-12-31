"""tunaOS#5433: grouper:pantheon installs the stack that tunaos-packages builds.

The apt list named the retired gurnard PPA's packages. Ubuntu resolute has no
Pantheon, and Tideforge builds it under elementary's newer names
(`io.elementary.panel.*`, not `wingpanel-indicator-*`).

SERVED is the part of the list that only Tideforge can supply, read from
ghcr.io/tuna-os/tunaos-repo/tideforge/ubuntu Packages.gz on 2026-12-31
(amd64). The rest of the list is in resolute main or universe.
"""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SERVED = {
    "elementary-default-settings",
    "gala",
    "io.elementary.applications-menu",
    "io.elementary.bluetooth-daemon",
    "io.elementary.dock",
    "io.elementary.greeter",
    "io.elementary.initial-setup",
    "io.elementary.notifications",
    "io.elementary.panel.bluetooth",
    "io.elementary.panel.datetime",
    "io.elementary.panel.keyboard",
    "io.elementary.panel.network",
    "io.elementary.panel.nightlight",
    "io.elementary.panel.notifications",
    "io.elementary.panel.power",
    "io.elementary.panel.sound",
    "io.elementary.portals",
    "io.elementary.quick-settings",
    "io.elementary.settings",
    "io.elementary.settings-daemon",
    "io.elementary.stylesheet",
    "io.elementary.tasks",
    "io.elementary.terminal",
    "io.elementary.wingpanel",
    "maya-calendar",
    "pantheon-agent-polkit",
    "pantheon-files",
    "pantheon-photos",
    "pantheon-xsession-settings",
}


def config():
    return tomllib.loads((ROOT / "tunaos.toml").read_text())


def apt():
    return config()["desktops"]["pantheon"]["packages"]["apt"]


def test_grouper_declares_pantheon_and_holds_it_from_promotion():
    flavors = {f["id"]: f for f in config()["variants"]["grouper"]["flavors"]}
    pantheon = flavors["pantheon"]
    assert pantheon["build_image"] is True
    assert pantheon["promotion_hold"] is True
    assert pantheon["platforms"] == ["linux/amd64"]
    for unproven in ("build_iso", "build_qcow2", "luks_e2e"):
        assert pantheon[unproven] is False, unproven


def test_the_stack_comes_from_tideforge_not_the_ppa():
    assert "ppa" not in apt()
    assert [(r["uri"], r["condition"]) for r in apt()["repos"]] == [
        ("https://repo.tunaos.org/tideforge/ubuntu/", "ubuntu")
    ]


def test_every_served_package_is_installed():
    assert SERVED <= set(apt()["required"]), SERVED - set(apt()["required"])


def test_no_elementary_name_is_outside_what_tideforge_serves():
    """One unknown name fails the whole apt transaction."""
    from_archive = {"elementary-icon-theme"}
    elementary = {
        n
        for n in apt()["required"]
        if n.startswith(("io.elementary.", "pantheon-", "wingpanel", "elementary-"))
    }
    assert elementary - from_archive <= SERVED, elementary - from_archive - SERVED
