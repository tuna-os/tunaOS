"""tunaOS#5608: the Xfce session snap is strictly confined, with its manual plugs connected.

The in-house session snaps shipped with `confinement: devmode` because nobody
had written the interface set of a strict session. The Xfce session runs as
one app on a private bus, so one plug set covers every component; snapper/ci.sh
connects the plugs snapd does not auto-connect (login-session-control,
login-session-observe, hardware-observe) into the connections list that
snapper-connect applies before the display manager starts. The private session
bus disables AppArmor mediation (`<apparmor mode="disabled"/>`) so Xfce
services can own their bus names inside the snap, and snapd's wayland slot
allows wlroots' `/dev/shm/wlroots-??????` buffers (not yet measured in a run;
see docs/UBUNTU-CORE-DESKTOP.md). The boot gate fails on any AppArmor denial of
the session snap's own profiles. The other four in-house
sessions stay on devmode until their gates prove the same set. A new in-house
snap lands here too: the first test names every snap it knows, so it forces the
explicit strict-or-devmode choice.

Falsification: structural. Revert `confinement: strict` or `login-session-observe`
in the Xfce recipe, the connection lines in seed_overlay(), `<apparmor
mode="disabled"/>` in session.conf, or the wlroots compositor shm patch, and
the matching test goes red.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
SNAPS = ROOT / "snapper" / "snaps"
CI = ROOT / "snapper" / "ci.sh"
BOOTCIFY = ROOT / "snapper" / "bootcify.sh"
REPORT = ROOT / "snapper" / "rootfs" / "usr" / "libexec" / "snapper-report"
SNAPD_PATCHES = ROOT / "snapper" / "snapd"

# The in-house sessions already proven strict. Each following slice of #5608
# adds its snap here when it flips.
STRICT = {"xfce-desktop-session"}

# Plugs snapd never auto-connects: the session needs an explicit
# `snap connect` of each to the system slot. `login-session-observe` is needed
# by libseat/libsystemd to read `/run/systemd/sessions/*`. Run 52356491836,
# before this connection existed, logged in its serial.log:
# "[libseat] [libseat/backend/logind.c:604] Could not check if session was
# active: Permission denied", then "Failed to start a DRM session". The other plugs
# the session declares (desktop, desktop-legacy, opengl, network, home,
# audio-playback) connect automatically at install.
MANUAL_PLUGS = ("login-session-control", "login-session-observe", "hardware-observe")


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
    # Comments name the plugs too, so check the executable lines only.
    code = "\n".join(
        line for line in seed.splitlines() if not line.lstrip().startswith("#")
    )
    generic = re.search(r"for plug_name in ([^;\n]+); do", code)
    assert generic, "no generic plug loop in seed_overlay()"
    assert generic.group(1).split() == ["login-session-control", "hardware-observe"]
    assert re.search(
        r'echo "\$\{snap_name\}:\$\{plug_name\} :\$\{plug_name\}" \| sudo tee -a '
        r'"\$o/usr/share/snapper/connections\.txt"',
        code,
    ), "the generic loop no longer appends the connection line"
    # login-session-observe is Xfce-only: the other four recipes do not declare it.
    xfce_only = re.search(
        r'if \[ "\$snap_name" = "xfce-desktop-session" \]; then\s*\n'
        r'\s*echo "\$\{snap_name\}:login-session-observe :login-session-observe" '
        r'\| sudo tee -a "\$o/usr/share/snapper/connections\.txt"[^\n]*\n'
        r"\s*fi",
        code,
    )
    assert xfce_only, "the Xfce login-session-observe connect line is missing"
    assert code.count("login-session-observe") == 2  # the echo's plug and slot


def test_the_display_manager_starts_after_snapper_connect():
    bootcify = BOOTCIFY.read_text(encoding="utf-8")
    assert "After=snapper-connect.service" in bootcify


def test_the_private_session_bus_disables_apparmor_mediation():
    for snap in sorted(STRICT):
        conf = SNAPS / snap / "scripts" / "session.conf"
        root = ET.fromstring(conf.read_text(encoding="utf-8"))
        aa = root.find("apparmor")
        assert aa is not None and aa.get("mode") == "disabled", snap


def test_the_strict_session_keeps_the_base_data_dirs():
    # No failure was measured that needs the base /usr/share out of the search
    # path, so the strict recipe keeps the entry it had on devmode.
    for snap in sorted(STRICT):
        xdg_data = recipe(snap)["environment"]["XDG_DATA_DIRS"]
        assert xdg_data.split(":") == ["$SNAP/usr/share", "/usr/share"], (snap, xdg_data)


def boot_body() -> str:
    body = CI.read_text(encoding="utf-8")
    start = body.index("\nboot() {")
    end = body.index("\n}\n", start)
    return body[start:end]


def test_snapper_report_lists_the_denials_of_the_session_snap():
    report = REPORT.read_text(encoding="utf-8")
    # The section reads the snap name from the session marker, not a fixed name.
    assert "--- apparmor session denials" in report
    section = report[report.index("--- apparmor session denials") :]
    section = section.split("\n--- ", 1)[0] if "\n--- " in section else section
    assert 'apparmor="DENIED"' in section
    assert "snap\\.${session_snap}\\." in section
    # An in-house session writes the marker; the section must sit under it.
    assert report.index("/usr/share/snapper/session ]") < report.index(
        "--- apparmor session denials"
    )


def test_boot_gate_fails_on_denials_of_the_session_snap():
    boot = boot_body()
    lines = boot.splitlines()
    check = next(
        (i for i, l in enumerate(lines) if "apparmor session denials" in l), None
    )
    assert check is not None, "boot() does not read the session denials"
    passed = next(i for i, l in enumerate(lines) if "boot gate passed" in l)
    assert check < passed, "the denial check runs after the gate has passed"
    # The first `exit` of boot() is the session-up failure; the denial check
    # fails the gate with its own exit, and saves the lines as evidence.
    window = "\n".join(lines[check:passed])
    assert "exit 1" in window
    assert "session-denials.txt" in window
    # A missing section must not pass silently.
    assert "::error::" in window


def test_snapd_allows_wlroots_compositor_shared_memory():
    patch = SNAPD_PATCHES / "0005-wlroots-compositor-shared-memory.patch"
    assert patch.is_file()
    text = patch.read_text(encoding="utf-8")
    assert "+owner /dev/shm/wlroots-?????? rw," in text
