"""tunaOS#5608: the Xfce session snap is strictly confined, with its manual plugs connected.

The in-house session snaps shipped with `confinement: devmode` because nobody
had written the interface set of a strict session. The Xfce session runs as
one app on a private bus, so one plug set covers every component; snapper/ci.sh
connects the two plugs snapd does not auto-connect (login-session-control,
hardware-observe) into the connections list that snapper-connect applies
before the display manager starts. The other four in-house sessions stay on
devmode until their gates prove the same set. A new in-house snap lands here
too: the first test names every snap it knows, so it forces the explicit
strict-or-devmode choice.

Falsification: structural. Revert `confinement: strict` in the Xfce recipe,
or the LOCAL_SNAPS connection loop in seed_overlay(), and the matching test
goes red.
"""

from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
SNAPS = ROOT / "snapper" / "snaps"
CI = ROOT / "snapper" / "ci.sh"
BOOTCIFY = ROOT / "snapper" / "bootcify.sh"

# The in-house sessions already proven strict. Each following slice of #5608
# adds its snap here when it flips.
STRICT = {"xfce-desktop-session"}

# Plugs snapd never auto-connects: the session needs an explicit
# `snap connect` of each to the system slot. The other plugs the session
# declares (desktop, desktop-legacy, opengl, network, home, audio-playback)
# connect automatically at install.
MANUAL_PLUGS = ("login-session-control", "hardware-observe")


def recipe(snap: str) -> dict:
    path = SNAPS / snap / "snap" / "snapcraft.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def inhouse_snaps() -> list[str]:
    # Directories with a snapcraft recipe; the upstream sessions beside them
    # carry only an upstream.env.
    return sorted(p.parent.parent.name for p in SNAPS.glob("*/snap/snapcraft.yaml"))


def test_only_the_proven_sessions_are_strict():
    snaps = inhouse_snaps()
    assert snaps == [
        "cosmic-desktop-session",
        "niri-desktop-session",
        "pantheon-desktop-session",
        "tuna-desktop-session",
        "xfce-desktop-session",
    ]
    for snap in snaps:
        want = "strict" if snap in STRICT else "devmode"
        assert recipe(snap)["confinement"] == want, snap


def test_the_strict_session_declares_the_seat_and_hardware_plugs():
    for snap in sorted(STRICT):
        plugs = recipe(snap)["apps"][snap]["plugs"]
        for plug in MANUAL_PLUGS:
            assert plug in plugs, f"{snap}: {plug}"


def seed_overlay_body() -> str:
    body = CI.read_text(encoding="utf-8")
    start = body.index("seed_overlay() {")
    end = body.index("\n}\n", start)
    return body[start:end]


def test_ci_connects_the_manual_plugs_of_each_seeded_session_snap():
    seed = seed_overlay_body()
    assert "LOCAL_SNAPS" in seed
    assert "connections.txt" in seed
    for plug in MANUAL_PLUGS:
        assert plug in seed, plug


def test_the_display_manager_starts_after_snapper_connect():
    bootcify = BOOTCIFY.read_text(encoding="utf-8")
    assert "After=snapper-connect.service" in bootcify
