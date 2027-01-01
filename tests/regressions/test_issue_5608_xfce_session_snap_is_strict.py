"""tunaOS#5608: the groundwork for strictly confined in-house session snaps.

The Xfce and Tuna session snaps are `confinement: strict`; the other in-house
snaps are still `devmode`. Strict Xfce passed `gate (xfce)` in run
53082766604. Strict Tuna is unproven until `gate (tuna)` passes. What is in
place: snapper/ci.sh connects the plugs snapd does not auto-connect, each strict
recipe holds the plugs and bus names that its devmode record showed, and the
boot gate fails on any AppArmor denial of the session snap's own profiles. A new
in-house snap lands here too: the first test names every snap it knows, so it
forces the explicit strict-or-devmode choice.

The gate check runs in its own process, as in build-snapper.yml: it used an
array no earlier step of that process had set, and every gate with a session up
failed without an error line (run 52670972520).

Falsification: structural. Remove `desktop_specs` from session_denials_gate(),
`login-session-observe` in a strict recipe or the connection lines in
seed_overlay(), or loosen the denial filter so that `peer_label=` matches, and
the matching test goes red.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from xml.etree import ElementTree

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
SNAPS = ROOT / "snapper" / "snaps"
CI = ROOT / "snapper" / "ci.sh"
BOOTCIFY = ROOT / "snapper" / "bootcify.sh"
REPORT = ROOT / "snapper" / "rootfs" / "usr" / "libexec" / "snapper-report"
FILTER = REPORT.with_name("snapper-session-denials")
CHECK = ROOT / "snapper" / "check-session-denials"

# The in-house sessions set to strict. Each slice of #5608 adds its snap here
# when it flips.
STRICT = {"tuna-desktop-session", "xfce-desktop-session"}

# The sessions whose recipe already declares the manual plugs below.
PLUGGED = ("tuna-desktop-session", "xfce-desktop-session")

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


def test_only_the_flipped_sessions_are_strict():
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


def test_the_strict_sessions_declare_the_seat_and_hardware_plugs():
    for snap in PLUGGED:
        plugs = recipe(snap)["apps"][snap]["plugs"]
        for plug in MANUAL_PLUGS:
            assert plug in plugs, f"{snap}: {plug}"


def seed_overlay_body() -> str:
    body = CI.read_text(encoding="utf-8")
    start = body.index("seed_overlay() {")
    end = body.index("\n}\n", start)
    return body[start:end]


def test_ci_connects_the_manual_plugs_of_each_seeded_session_snap():
    assert '"$o/usr/share/snapper/connections.txt"' in seed_overlay_body()
    for snap in inhouse_snaps():
        lines = seeded_connections(snap)
        for plug in ("login-session-control", "hardware-observe"):
            assert f"{snap}:{plug} :{plug}" in lines, lines


def test_the_display_manager_starts_after_snapper_connect():
    bootcify = BOOTCIFY.read_text(encoding="utf-8")
    assert "After=snapper-connect.service" in bootcify


def test_the_strict_sessions_keep_the_base_data_dirs():
    # No failure was measured that needs the base /usr/share out of the search
    # path.
    for snap in PLUGGED:
        xdg_data = recipe(snap)["environment"]["XDG_DATA_DIRS"]
        assert xdg_data.split(":") == ["$SNAP/usr/share", "/usr/share"], (snap, xdg_data)


def boot_body() -> str:
    body = CI.read_text(encoding="utf-8")
    start = body.index("\nboot() {")
    end = body.index("\n}\n", start)
    return body[start:end]


SESSION = "xfce-desktop-session"
# The two forms a denial of the session snap takes: a kernel line names it in
# profile=, a D-Bus line (from dbus-daemon) names it in label=.
FILE_DENIAL = (
    'audit: type=1400 audit(1.1:1): apparmor="DENIED" operation="open" '
    f'profile="snap.{SESSION}.{SESSION}" name="/dev/shm/x"'
)
DBUS_DENIAL = (
    "audit: type=1107 audit(1.2:2): pid=1 msg='apparmor=\"DENIED\" "
    'operation="dbus_method_call" name="org.example" pid=2 '
    f'label="snap.{SESSION}.{SESSION}" peer_label="unconfined"\''
)
# Denials of other profiles that name the session snap: none of them counts.
OTHERS = [
    "audit: type=1107 audit(1.3:3): pid=1 msg='apparmor=\"DENIED\" "
    'operation="dbus_method_call" label="snap.pipewire.wireplumber-bin" '
    f'peer_label="snap.{SESSION}.{SESSION}"\'',
    'audit: type=1400 audit(1.4:4): apparmor="DENIED" operation="connect" '
    'profile="snap.pipewire.pipewire-bin" '
    f'peer_label="snap.{SESSION}.{SESSION}"',
    'audit: type=1400 audit(1.5:5): apparmor="DENIED" operation="mount" '
    f'profile="snap-update-ns.{SESSION}"',
]


def report_text(*section: str, with_section: bool = True) -> str:
    head = f"--- apparmor session denials: {SESSION}\n" if with_section else ""
    body = "".join(f"{line}\n" for line in section) if with_section else ""
    # A denial outside the section (the general tail) is never counted.
    return f"--- apparmor denials\n{FILE_DENIAL}\n{head}{body}--- gdm journal\n"


def test_the_denial_filter_keeps_only_the_session_snaps_own_lines():
    journal = "\n".join([FILE_DENIAL, DBUS_DENIAL, *OTHERS, "unrelated"]) + "\n"
    out = subprocess.run(
        [str(FILTER), SESSION], input=journal, capture_output=True, text=True
    )
    assert out.returncode == 0, out.stderr
    assert sorted(out.stdout.splitlines()) == sorted([FILE_DENIAL, DBUS_DENIAL])


@pytest.mark.parametrize(
    ("report", "status", "denials"),
    [
        (report_text(FILE_DENIAL), 2, [FILE_DENIAL]),
        (report_text(DBUS_DENIAL), 2, [DBUS_DENIAL]),
        (report_text(), 0, []),
        (report_text(with_section=False), 1, []),
        # The kernel also writes audit lines to the serial console, so another
        # snap's denial can land inside the section.
        (report_text(*OTHERS), 0, []),
    ],
    ids=["file-denial", "dbus-denial", "none", "no-section", "other-snaps"],
)
def test_the_boot_gate_check(tmp_path, report, status, denials):
    last = tmp_path / "last-report.txt"
    last.write_text(report, encoding="utf-8")
    saved = tmp_path / "session-denials.txt"
    out = subprocess.run(
        [str(CHECK), str(last), SESSION, str(saved)], capture_output=True, text=True
    )
    assert out.returncode == status, out.stderr
    text = saved.read_text(encoding="utf-8") if saved.exists() else ""
    assert text.splitlines() == denials


def test_the_gate_and_the_report_run_these_scripts():
    boot = boot_body()
    assert boot.index("session_denials_gate") < boot.index("boot gate passed")
    report = REPORT.read_text(encoding="utf-8")
    assert "/usr/libexec/snapper-session-denials" in report


def test_the_session_reports_the_seat_calls_libseat_makes_silently(tmp_path):
    # libseat logs nothing when reading the session or connecting to the system
    # bus fails (run 52425515838), so the session script tries both first. Both
    # fail here, and the session must still start.
    snap = tmp_path / "snap"
    data = snap / "usr" / "share" / "xfce4" / "labwc"
    data.mkdir(parents=True)
    (data / "labwc-rc.xml").write_text("<labwc_config/>\n", encoding="utf-8")
    (data / "labwc-environment").write_text("\n", encoding="utf-8")
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in {
        "dbus-send": 'echo "dbus-send $*: Permission denied" >&2; exit 1',
        "dbus-run-session": "echo session-started",
        "xdg-user-dirs-update": "exit 0",
    }.items():
        (stubs / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        (stubs / name).chmod(0o755)
    env = {"PATH": f"{stubs}:/usr/bin:/bin", "SNAP": str(snap)}
    for var in ("CONFIG", "CACHE", "DATA", "STATE"):
        env[f"XDG_{var}_HOME"] = str(tmp_path / var.lower())
    env["XDG_SESSION_ID"] = "no-such-session"
    script = SNAPS / SESSION / "scripts" / "run-session.sh"
    out = subprocess.run(["sh", str(script)], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "session-started" in out.stdout
    # The session file read, with its error.
    assert "/run/systemd/sessions/no-such-session" in out.stderr
    # The system bus call, with its error.
    assert "org.freedesktop.login1.Manager.GetSession string:no-such-session" in out.stderr
    assert "Permission denied" in out.stderr


@pytest.mark.parametrize(
    ("desktop", "report", "status", "message"),
    [
        ("gnome", report_text(with_section=False), 0, ""),
        ("xfce", report_text(), 0, ""),
        ("xfce", report_text(FILE_DENIAL), 1, "AppArmor denied"),
        ("xfce", report_text(with_section=False), 1, "cannot read"),
    ],
    ids=["gnome", "xfce-none", "xfce-denial", "xfce-no-section"],
)
def test_the_denial_gate_runs_in_its_own_process(
    tmp_path, desktop, report, status, message
):
    # build-snapper.yml runs each ci.sh subcommand in its own process, under
    # `set -u`: nothing an earlier step set is there. Every gate of run
    # 52670972520 that had a session up ended on an unset LOCAL_SNAPS.
    (tmp_path / "last-report.txt").write_text(report, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "LOCAL_SNAPS"}
    env.update(DESKTOP=desktop, EVIDENCE=str(tmp_path), WORK=str(tmp_path / "work"))
    out = subprocess.run(
        ["bash", str(CI), "session_denials_gate"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert "unbound variable" not in out.stderr
    assert out.returncode == status, out.stderr
    assert message in out.stderr


def audit(stamp: str, pid: int, body: str) -> str:
    return f"audit: type=1400 audit({stamp}): {body} pid={pid} fd={pid + 1}"


FILE_BODY = (
    'apparmor="ALLOWED" operation="open" '
    f'profile="snap.{SESSION}.{SESSION}" name="/dev/shm/x"'
)
DBUS_ALLOWED = (
    "audit: type=1107 audit(2.2:2): pid=1 msg='apparmor=\"ALLOWED\" "
    'operation="dbus_method_call" name="org.example" '
    f'label="snap.{SESSION}.{SESSION}" peer_label="unconfined"\''
)
SECCOMP = (
    "audit: type=1326 audit({stamp}): uid=1000 pid={pid} comm=\"labwc\" "
    f'exe="/snap/{SESSION}/x1/usr/bin/labwc" sig=0 syscall=41 ip={{ip}} code=0x7ffc0000'
)
NOT_ALLOWED = [
    FILE_DENIAL,
    'audit: type=1400 audit(1.4:4): apparmor="ALLOWED" operation="connect" '
    'profile="snap.pipewire.pipewire-bin" '
    f'peer_label="snap.{SESSION}.{SESSION}"',
    'audit: type=1400 audit(1.5:5): apparmor="ALLOWED" operation="mount" '
    f'profile="snap-update-ns.{SESSION}"',
    'audit: type=1326 audit(1.6:6): pid=9 exe="/snap/pipewire/1/bin/pw" syscall=41',
]
ALLOWED_JOURNAL = [
    audit("1.1:1", 100, FILE_BODY),
    audit("9.9:77", 4242, FILE_BODY),
    DBUS_ALLOWED,
    SECCOMP.format(stamp="3.1:1", pid=5, ip="0x7f01"),
    SECCOMP.format(stamp="3.2:2", pid=6, ip="0x7f99"),
    *NOT_ALLOWED,
]


def seccomp(subj: str, exe: str) -> str:
    return (
        "audit: type=1326 audit(4.1:1): uid=1000 pid=7 "
        f'subj={subj} comm="x" exe="{exe}" syscall=41 ip=0x7f01'
    )


def allowed(*journal: str) -> list[str]:
    out = subprocess.run(
        [str(FILTER), SESSION, "allowed"],
        input="".join(f"{line}\n" for line in journal),
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stderr
    return out.stdout.splitlines()


@pytest.mark.parametrize(
    "subj",
    [
        f"snap.{SESSION}.{SESSION}",
        f'"snap.{SESSION}.{SESSION}"',
        f"=snap.{SESSION}.{SESSION}",
    ],
)
def test_seccomp_lines_are_selected_by_the_confined_profile(subj):
    # The session script's shell and the layout binaries run under the snap's
    # profile from a path outside /snap/<session>/.
    assert len(allowed(seccomp(subj, "/usr/bin/dbus-daemon"))) == 1


@pytest.mark.parametrize(
    "subj",
    ["snap.pipewire.pipewire", f"snap-update-ns.{SESSION}", "unconfined"],
)
def test_seccomp_lines_of_other_profiles_are_dropped(subj):
    assert allowed(seccomp(subj, f"/snap/{SESSION}/x1/usr/bin/labwc")) == []


def run_report(tmp_path, start: str, end: str, journal: list[str]) -> str:
    """Run a part of snapper-report with a journalctl that, like the real one,
    leaves out the lines of daemons when asked for the kernel's with -k."""
    report = REPORT.read_text(encoding="utf-8")
    block = report[report.index(start) : report.index(end)]
    session = tmp_path / "session"
    session.write_text(f"{SESSION} x\n", encoding="utf-8")
    block = block.replace("/usr/share/snapper/session", str(session))
    block = block.replace("/usr/libexec/snapper-session-denials", str(FILTER))
    (tmp_path / "journal").write_text(
        "".join(f"{line}\n" for line in journal), encoding="utf-8"
    )
    stub = tmp_path / "journalctl"
    stub.write_text(
        "#!/bin/sh\n"
        'case " $* " in\n'
        f"*' -k '*) grep -v type=1107 {tmp_path}/journal ;;\n"
        f"*) cat {tmp_path}/journal ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    out = subprocess.run(
        ["sh", "-c", block],
        env={"PATH": f"{tmp_path}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stderr
    return out.stdout


def session_sections(tmp_path, journal: list[str]) -> str:
    start = "read -r session_snap"
    return run_report(tmp_path, start, 'echo "--- gdm journal"', journal)


def test_the_report_sections_reach_the_gate_and_the_evidence(tmp_path):
    report = session_sections(tmp_path, [DBUS_DENIAL, DBUS_ALLOWED])
    saved = save_allowed(tmp_path, "xfce", report).read_text(encoding="utf-8")
    assert 'name="org.example"' in saved
    out = subprocess.run(
        [str(CHECK), str(tmp_path / "last-report.txt"), SESSION, str(tmp_path / "denied")]
    )
    assert out.returncode == 2


def test_the_general_denial_tail_reads_the_whole_journal(tmp_path):
    out = run_report(
        tmp_path,
        'echo "--- apparmor denials"',
        'echo "--- display manager"',
        [DBUS_DENIAL],
    )
    assert DBUS_DENIAL in out


def test_the_session_output_keeps_the_later_lines(tmp_path):
    out = run_report(
        tmp_path,
        'echo "--- gate session output',
        '\nfi\necho "--- branding"',
        [f"line-{n}" for n in range(1, 251)],
    )
    assert "line-200\n" in out
    assert "line-201\n" not in out


def test_a_cut_allowed_list_keeps_every_kind_and_says_so(tmp_path):
    files = [
        audit("1.1:1", 1, FILE_BODY.replace("shm/x", f"shm/{n}")) for n in range(420)
    ]
    calls = SECCOMP.format(stamp="3.1:1", pid=5, ip="0x7f01")
    report = session_sections(tmp_path, [*files, calls, DBUS_ALLOWED])
    text = save_allowed(tmp_path, "xfce", report).read_text(encoding="utf-8")
    assert "syscall=41" in text
    assert 'name="org.example"' in text
    assert "snapper-cut: file: 420 lines, first 400 shown" in text.splitlines()
    assert sum('name="/dev/shm/' in line for line in text.splitlines()) == 400


def test_a_cut_denial_list_says_so(tmp_path):
    files = [FILE_DENIAL.replace("shm/x", f"shm/{n}") for n in range(70)]
    report = session_sections(tmp_path, [*files, DBUS_DENIAL])
    (tmp_path / "last-report.txt").write_text(report, encoding="utf-8")
    saved = tmp_path / "session-denials.txt"
    out = subprocess.run(
        [str(CHECK), str(tmp_path / "last-report.txt"), SESSION, str(saved)]
    )
    assert out.returncode == 2
    text = saved.read_text(encoding="utf-8")
    assert "snapper-cut: file: 70 lines, first 60 shown" in text.splitlines()
    assert DBUS_DENIAL in text


def test_a_report_without_the_allowed_section_is_a_warning(tmp_path):
    (tmp_path / "last-report.txt").write_text(report_text(), encoding="utf-8")
    env = {**os.environ, "DESKTOP": "xfce", "EVIDENCE": str(tmp_path)}
    env["WORK"] = str(tmp_path / "work")
    out = subprocess.run(
        ["bash", str(CI), "session_allowed_save"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0
    assert "::warning::" in out.stderr


def assert_allowed_list(lines: list[str]) -> None:
    assert len(lines) == 3, lines
    assert sum('name="/dev/shm/x"' in line for line in lines) == 1
    assert sum('name="org.example"' in line for line in lines) == 1
    assert sum(f'exe="/snap/{SESSION}/' in line for line in lines) == 1


def test_the_allowed_filter_lists_what_strict_would_block_once():
    out = subprocess.run(
        [str(FILTER), SESSION, "allowed"],
        input="\n".join(ALLOWED_JOURNAL) + "\n",
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stderr
    assert_allowed_list(out.stdout.splitlines())


def test_the_allowed_filter_keeps_its_own_output():
    # The gate filters the report section again: nothing may be lost there.
    audit_transport = (
        f"SECCOMP auid=1000 uid=1000 subj=snap.{SESSION}.{SESSION} pid=8 "
        'exe="/usr/bin/dash" syscall=50'
    )
    once = allowed(*ALLOWED_JOURNAL, audit_transport)
    assert len(once) == 4, once
    assert allowed(*once) == once


def save_allowed(tmp_path, desktop: str, report: str | None):
    if report is not None:
        (tmp_path / "last-report.txt").write_text(report, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "LOCAL_SNAPS"}
    env.update(DESKTOP=desktop, EVIDENCE=str(tmp_path), WORK=str(tmp_path / "work"))
    out = subprocess.run(
        ["bash", str(CI), "session_allowed_save"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stderr
    return tmp_path / "session-allowed.txt"


def test_the_gate_saves_the_allowed_section_of_the_report(tmp_path):
    # The serial console ends lines with CR LF.
    report = "\r\n".join(
        [
            f"--- apparmor session allowed: {SESSION}",
            *ALLOWED_JOURNAL,
            "--- gdm journal",
            audit("8.8:8", 1, FILE_BODY.replace("shm/x", "outside")),
            "",
        ]
    )
    text = save_allowed(tmp_path, "xfce", report).read_text(encoding="utf-8")
    assert "\r" not in text
    assert_allowed_list(text.splitlines())


@pytest.mark.parametrize(
    ("desktop", "report"),
    [("xfce", report_text()), ("xfce", ""), ("xfce", None), ("gnome", report_text())],
    ids=["no-section", "empty-report", "no-report", "gnome"],
)
def test_saving_the_allowed_list_never_fails_the_gate(tmp_path, desktop, report):
    assert not save_allowed(tmp_path, desktop, report).exists()


def test_the_allowed_list_is_saved_also_when_the_session_did_not_start():
    boot = boot_body()
    assert boot.index("session_allowed_save") < boot.index("did not start in")


# What the devmode gate of run 52779447825 recorded for the Xfce session: the
# plugs that cover its ALLOWED lines, and the bus names it binds.
XFCE_RECORDED_CONNECTIONS = {
    "accountsservice": "accountsservice:accountsservice",
    "mount-observe": ":mount-observe",
    "shutdown": ":shutdown",
}
XFCE_BUS_NAMES = {
    "org.freedesktop.FileManager1",
    "org.freedesktop.Notifications",
    "org.gtk.Settings",
    "org.kde.StatusNotifierWatcher",
    "org.xfce.FileManager",
    "org.xfce.Notifyd",
    "org.xfce.Panel",
    "org.xfce.SessionManager",
    "org.xfce.SettingsDaemon",
    "org.xfce.Thunar",
    "org.xfce.Xfconf",
    "org.xfce.xfdesktop",
}


def test_the_xfce_session_owns_the_bus_names_it_binds():
    data = recipe(SESSION)
    slots = data.get("slots", {})
    owned = {
        slots[name]["name"]
        for name in data["apps"][SESSION]["slots"]
        if name in slots
        and slots[name]["interface"] == "dbus"
        and slots[name]["bus"] == "session"
    }
    assert owned == XFCE_BUS_NAMES


def seeded_connections(snap: str) -> list[str]:
    """Run the loop of seed_overlay() that writes the in-house connections."""
    body = CI.read_text(encoding="utf-8")
    start = body.index('for snap_name in "${LOCAL_SNAPS[@]}"; do\n\t\tfor plug_name')
    loop = body[start : body.index('echo "connections:', start)]
    loop = loop.replace('sudo tee -a "$o/usr/share/snapper/connections.txt" >/dev/null', "cat >&2")
    out = subprocess.run(
        ["bash", "-euc", f'LOCAL_SNAPS=({snap}); f() {{ local snap_name plug_name\n{loop}}}; f'],
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stderr
    return out.stderr.splitlines()


# What the devmode gate of run 53082766604 recorded for the Tuna session.
TUNA_RECORDED_CONNECTIONS = {
    "accountsservice": "accountsservice:accountsservice",
    "login-session-observe": ":login-session-observe",
    "mount-observe": ":mount-observe",
    "network-manager": "network-manager:service",
    "polkit-agent": ":polkit-agent",
    "shutdown": ":shutdown",
}
TUNA_BUS_NAMES = {
    "org.freedesktop.Notifications",
    "org.freedesktop.a11y.Manager",
    "org.freedesktop.impl.portal.desktop.tuna",
    "org.gnome.Mutter.ColorManager",
    "org.gnome.Mutter.DisplayConfig",
    "org.gnome.Mutter.IdleMonitor",
    "org.gnome.Mutter.InputCapture",
    "org.gnome.Mutter.RemoteDesktop",
    "org.gnome.Mutter.ScreenCast",
    "org.gnome.Mutter.ServiceChannel",
    "org.gnome.ScreenSaver",
    "org.gnome.SessionManager",
    "org.gnome.SettingsDaemon.Color",
    "org.gnome.Shell",
    "org.gnome.Shell.AudioDeviceSelection",
    "org.gnome.Shell.Brightness",
    "org.gnome.Shell.Introspect",
    "org.gnome.Shell.Screencast",
    "org.gnome.Shell.Screenshot",
    "org.gnome.Shell.Wacom.PadOsd",
    "org.kde.StatusNotifierWatcher",
}
TUNA = "tuna-desktop-session"


def test_the_tuna_session_owns_the_bus_names_it_binds():
    data = recipe(TUNA)
    slots = data.get("slots", {})
    owned = {
        slots[name]["name"]
        for name in data["apps"][TUNA]["slots"]
        if name in slots
        and slots[name]["interface"] == "dbus"
        and slots[name]["bus"] == "session"
    }
    assert owned == TUNA_BUS_NAMES


@pytest.mark.parametrize(
    ("snap", "recorded"),
    [(SESSION, XFCE_RECORDED_CONNECTIONS), (TUNA, TUNA_RECORDED_CONNECTIONS)],
    ids=["xfce", "tuna"],
)
def test_the_recorded_plugs_are_declared_and_connected(snap, recorded):
    plugs = recipe(snap)["apps"][snap]["plugs"]
    lines = seeded_connections(snap)
    for plug, slot in recorded.items():
        assert plug in plugs, plug
        assert f"{snap}:{plug} {slot}" in lines, lines


def test_the_tuna_lock_screen_can_check_the_password():
    # tuna-compositor locks when idle and checks the password with PAM, which
    # runs unix_chkpwd or pam_extrausers_chkpwd. The gate never locks, so the
    # devmode record has no line for it.
    assert "pam-unix-chkpwd" in recipe(TUNA)["apps"][TUNA]["plugs"]
    lines = seeded_connections(TUNA)
    assert f"{TUNA}:pam-unix-chkpwd :pam-unix-chkpwd" in lines, lines


def test_the_xfce_session_gets_no_tuna_grant():
    lines = seeded_connections(SESSION)
    for plug in ("network-manager", "polkit-agent", "pam-unix-chkpwd"):
        assert not [line for line in lines if f":{plug} " in line], lines


@pytest.mark.parametrize("snap", sorted({"cosmic", "niri", "pantheon"}))
def test_the_devmode_sessions_get_no_recorded_plug(snap):
    lines = seeded_connections(f"{snap}-desktop-session")
    assert lines
    for plug in {*XFCE_RECORDED_CONNECTIONS, *TUNA_RECORDED_CONNECTIONS}:
        assert not [line for line in lines if f":{plug} " in line], lines


def test_the_tuna_session_keeps_systemctl_and_the_gnome_loaders_out(tmp_path):
    # tuna-compositor runs `systemctl --user` from PATH, which strict denies.
    # The call already failed in the devmode session ("display environment
    # import failed"). tuna-shell-gtk read the GNOME runtime's loaders.cache.
    stubs = tmp_path / "bin"
    stubs.mkdir()
    (stubs / "dbus-run-session").write_text(
        "#!/bin/sh\n"
        "command -v systemctl\n"
        "systemctl --user start x || echo systemctl-failed\n"
        'echo "pixbuf=${GDK_PIXBUF_MODULE_FILE-unset}"\n'
        'echo "pam=${TUNA_PAM_SERVICE-unset}"\n',
        encoding="utf-8",
    )
    (stubs / "dbus-run-session").chmod(0o755)
    snap = tmp_path / "snap"
    scripts = SNAPS / TUNA / "scripts"
    # The snap's layout, as the launcher part of the recipe installs it.
    for source, target in recipe(TUNA)["parts"]["launcher"]["organize"].items():
        installed = snap / target
        installed.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(scripts / source, installed)
    env = {
        "PATH": f"{stubs}:/usr/bin:/bin",
        "SNAP": str(snap),
        "GDK_PIXBUF_MODULE_FILE": "/snap/gnome-desktop-runtime/x1/loaders.cache",
    }
    for var in ("CONFIG", "CACHE", "DATA", "STATE"):
        env[f"XDG_{var}_HOME"] = str(tmp_path / var.lower())
    out = subprocess.run(
        ["sh", str(scripts / "run-session.sh")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    assert any(
        line.startswith(str(snap)) and line.endswith("/systemctl") for line in lines
    ), lines
    assert "systemctl-failed" in lines
    assert "pixbuf=unset" in lines
    # The package's `tuna-lock` file only includes `login`, and it is inside
    # the snap, where PAM does not look: name the host's service.
    assert "pam=login" in lines


def test_the_snapd_rule_for_the_tuna_record_is_for_tuna_only():
    patch = ROOT / "snapper" / "snapd" / "0009-session-snap-tuna-record.patch"
    added: dict[str, list[str]] = {}
    current = ""
    for line in patch.read_text(encoding="utf-8").splitlines():
        if line.startswith("+++ b/"):
            current = line[len("+++ b/") :]
        elif line.startswith("+"):
            added.setdefault(current, []).append(line[1:].strip())
    code = [
        line
        for line in added["interfaces/builtin/wayland.go"]
        if line and not line.startswith(("#", "//"))
    ]
    assert 'if slot.Snap.SnapName() == "tuna-desktop-session" {' in code
    assert [line for line in code if line.endswith(",") and "@{PROC}" in line] == [
        "owner @{PROC}/@{pid}/attr/current r,"
    ]
    assert "/etc/pam.d/{,*} r," in code
    # `snap connect` needs a system slot for the plug on Snapper.
    assert "implicitOnClassic:     true," in added["interfaces/builtin/pam_unix_chkpwd.go"][0]


@pytest.mark.parametrize("total", [301, 384], ids=["run-52883354798", "run-52779447825"])
def test_the_report_shows_every_file_line_of_a_recorded_run(tmp_path, total):
    # The file totals the two Xfce records reported when they were cut to 150.
    journal = [
        f'{FILE_BODY[:-1]}{n}" requested_mask="r"'
        for n in range(total)
    ]
    out = session_sections(tmp_path, journal)
    assert "snapper-cut:" not in out
    assert sum('name="/dev/shm/x' in line for line in out.splitlines()) == total


def test_the_report_still_caps_the_dbus_lines_at_150(tmp_path):
    journal = [DBUS_ALLOWED.replace("org.example", f"org.n{n}") for n in range(151)]
    out = session_sections(tmp_path, journal)
    assert "snapper-cut: dbus: 151 lines, first 150 shown" in out


def test_the_xfce_session_does_not_see_the_hosts_xdg_config():
    # xfce4-session read the host's /etc/xdg/autostart although
    # XDG_CONFIG_DIRS names only the snap's (run 52883354798), and no plug
    # but `desktop` grants that. The layout puts the snap's own /etc/xdg
    # there, with the autostart entries of its packages.
    layout = recipe(SESSION)["layout"]
    assert layout["/etc/xdg"] == {"bind": "$SNAP/etc/xdg"}


# The sources of the lines strict would deny (run 52963358121), removed inside
# the snap.


def test_the_session_keeps_systemctl_and_ice_files_out_of_reach(tmp_path):
    # labwc's own activation update also runs `systemctl --user`, and ICE
    # writes ~/.ICEauthority, a dot file the `home` plug leaves out.
    snap = tmp_path / "snap"
    data = snap / "usr" / "share" / "xfce4" / "labwc"
    data.mkdir(parents=True)
    (data / "labwc-rc.xml").write_text("<labwc_config/>\n", encoding="utf-8")
    (data / "labwc-environment").write_text("\n", encoding="utf-8")
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in {
        "dbus-send": "exit 0",
        "xdg-user-dirs-update": "exit 0",
        "dbus-run-session": (
            'echo "ICEAUTHORITY=$ICEAUTHORITY"\n'
            'echo "LABWC_UPDATE_ACTIVATION_ENV=$LABWC_UPDATE_ACTIVATION_ENV"\n'
            "printf 'arg=%s\\n' \"$@\""
        ),
    }.items():
        (stubs / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        (stubs / name).chmod(0o755)
    runtime = tmp_path / "runtime"
    env = {
        "PATH": f"{stubs}:/usr/bin:/bin",
        "SNAP": str(snap),
        "XDG_RUNTIME_DIR": str(runtime),
    }
    for var in ("CONFIG", "CACHE", "DATA", "STATE"):
        env[f"XDG_{var}_HOME"] = str(tmp_path / var.lower())
    script = SNAPS / SESSION / "scripts" / "run-session.sh"
    out = subprocess.run(["sh", str(script)], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    assert f"ICEAUTHORITY={runtime}/ICEauthority" in lines
    assert "LABWC_UPDATE_ACTIVATION_ENV=0" in lines
    # The services of the private bus still need the display.
    args = [line.removeprefix("arg=") for line in lines if line.startswith("arg=")]
    startup = args[args.index("--startup") + 1].split()
    assert startup[0] == "dbus-update-activation-environment"
    assert {"DISPLAY", "WAYLAND_DISPLAY", "XDG_CURRENT_DESKTOP"} <= set(startup[1:])
    assert "--systemd" not in startup


NOTIFYD = "/usr/lib/x86_64-linux-gnu/xfce4/notifyd/xfce4-notifyd"


def prime(tmp_path) -> Path:
    """Run the xfce part's override-prime on the two files of the packages
    (xfce4-notifyd 0.9.7, xfce4-session 4.20.4) that it changes."""
    autostart = tmp_path / "etc" / "xdg" / "autostart"
    autostart.mkdir(parents=True)
    (autostart / "xfce4-notifyd.desktop").write_text(
        "[Desktop Entry]\nType=Application\n"
        'Exec=sh -c "systemctl --user start xfce4-notifyd.service 2>/dev/null '
        f'|| exec {NOTIFYD}"\n',
        encoding="utf-8",
    )
    xfconf = tmp_path / "etc/xdg/xfce4/xfconf/xfce-perchannel-xml"
    xfconf.mkdir(parents=True)
    (xfconf / "xfce4-session.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<channel name="xfce4-session" version="1.0">\n'
        '  <property name="general" type="empty"/>\n'
        "</channel>\n",
        encoding="utf-8",
    )
    script = recipe(SESSION)["parts"]["xfce"]["override-prime"]
    stubs = "".join(
        f"{name}() {{ :; }}\n"
        for name in ("craftctl", "glib-compile-schemas", "update-mime-database")
    )
    # snapcraft runs override scripts with bash. The stubs need it too: dash
    # rejects a function name with a hyphen.
    out = subprocess.run(
        ["bash", "-euc", stubs + script], cwd=tmp_path, capture_output=True, text=True
    )
    assert out.returncode == 0, out.stderr
    return tmp_path / "etc" / "xdg"


def test_notifyd_starts_without_systemctl(tmp_path):
    entry = prime(tmp_path) / "autostart" / "xfce4-notifyd.desktop"
    execs = [
        line
        for line in entry.read_text(encoding="utf-8").splitlines()
        if line.startswith("Exec=")
    ]
    assert execs == [f"Exec={NOTIFYD}"]


def test_xfce4_session_starts_no_ssh_agent(tmp_path):
    channel = ElementTree.parse(
        prime(tmp_path) / "xfce4/xfconf/xfce-perchannel-xml/xfce4-session.xml"
    ).getroot()
    enabled = channel.find(
        "property[@name='startup']/property[@name='ssh-agent']"
        "/property[@name='enabled']"
    )
    assert enabled is not None
    assert (enabled.get("type"), enabled.get("value")) == ("bool", "false")
    # The package's own defaults stay.
    assert channel.find("property[@name='general']") is not None


def test_the_snapd_rules_for_the_remaining_reads_are_read_only():
    patch = ROOT / "snapper" / "snapd" / "0006-session-snap-xfce-reads.patch"
    rules = []
    target = ""
    for line in patch.read_text(encoding="utf-8").splitlines():
        if line.startswith("+++ "):
            target = line.removeprefix("+++ b/")
        elif target.endswith("wayland.go") and line.startswith("+/"):
            rules.append(line.removeprefix("+"))
    assert "/etc/writable/vconsole.conf r," in rules
    assert any(rule.endswith("/cpu.max r,") for rule in rules)
    for rule in rules:
        assert rule.endswith(" r,"), rule
        assert "**" not in rule, rule


def test_the_snapd_rules_let_the_strict_session_open_udmabuf():
    # Mesa's llvmpipe in labwc opens /dev/udmabuf, the one AppArmor line run
    # 53002465231 still recorded. The wayland slot tags devices, so the session
    # has a device cgroup: the AppArmor rule alone leaves the open refused.
    patch = ROOT / "snapper" / "snapd" / "0007-session-snap-udmabuf.patch"
    added: list[str] = []
    target = ""
    for line in patch.read_text(encoding="utf-8").splitlines():
        if line.startswith("+++ "):
            target = line.removeprefix("+++ b/")
        elif target.endswith("/wayland.go") and line.startswith("+"):
            added.append(line.removeprefix("+").strip())
    code = [line for line in added if line and not line.startswith(("#", "//"))]
    assert code == ["/dev/udmabuf rw,", 'spec.TagDevice(`KERNEL=="udmabuf"`)']


def test_the_snapd_rules_let_the_strict_session_start_its_bus():
    # dbus-daemon asks libapparmor for its own label with lsm_get_self_attr.
    # seccomp refused it with EPERM, libapparmor falls back to /proc only on
    # ENOSYS, and the daemon ended: "Failed to start message bus: Error getting
    # AppArmor context of bus" (run 53019784619, serial.log).
    patch = ROOT / "snapper" / "snapd" / "0008-session-snap-dbus-label.patch"
    added: dict[str, list[str]] = {}
    current = ""
    for line in patch.read_text(encoding="utf-8").splitlines():
        if line.startswith("+++ b/"):
            current = line[len("+++ b/") :]
        elif line.startswith("+"):
            added.setdefault(current, []).append(line[1:].strip())
    rules = [
        line
        for line in added["interfaces/builtin/wayland.go"]
        if line and not line.startswith("#")
    ]
    # One read-only syscall: nothing for the other calls the record names.
    assert rules == ["lsm_get_self_attr"]
    assert any(
        "lsm_get_self_attr" in line
        for line in added["interfaces/builtin/wayland_test.go"]
    )
