"""tunaOS#5352: the stage record of a failed install says who the installer
runs as, and xfwl4's cursor line does not push the evidence out of it.

wolffish:xfce (image-installer run 52962383785, USB and CD): polkit denied
fishermand's ConfigureTarget at the Install press and the install never
started. The record could not say why. xfwl4 logs "Failed to find cursor for
name default" about 40 times a second, which filled the journal and frontend
sections, and no section had the state of the logind sessions.

Falsification: behavioural. Each test runs the section's own shell command
against stub tools. On the unfixed guest_checks.py the journal section holds
only cursor lines, the frontend section keeps them, and there is no "session"
section.
"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

E2E = Path(__file__).resolve().parents[2] / "scripts/installer-e2e"

# A line of the run, as journalctl prints it.
CURSOR = (
    "[ 1264.2] wolffish medium-live-session[6250]:  INFO xfwl4::core::cursor: "
    "Failed to find cursor for name default; using fallback: No cursor available for name default"
)


def load():
    sys.path.insert(0, str(E2E))
    spec = importlib.util.spec_from_file_location("run_e2e_5352", E2E / "run_e2e.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


run_e2e = load()


def section(name):
    return {n: cmd for n, cmd, _ in run_e2e.DAEMON_SECTIONS}[name]


def run_with_stubs(tmp_path, cmd, stubs):
    """Run cmd with each stub as a shell script body on PATH."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    for name, body in {"sudo": 'exec "$@"', **stubs}.items():
        (bindir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bindir / name).chmod(0o755)
    done = subprocess.run(
        ["sh", "-c", cmd],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"},
    )
    return done.stdout


def journalctl_stub(tmp_path, before):
    """A journal with `before` and then 5000 cursor lines; -n N is honoured."""
    log = tmp_path / "journal.log"
    log.write_text("\n".join([before] + [CURSOR] * 5000) + "\n")
    return (
        'n=""; while [ $# -gt 0 ]; do [ "$1" = -n ] && n="$2"; shift; done\n'
        f'if [ -n "$n" ]; then tail -n "$n" "{log}"; else cat "{log}"; fi'
    )


def test_the_journal_section_reaches_past_the_cursor_spam(tmp_path):
    reason = "[ 700.0] wolffish systemd-logind[5790]: Session 3 logged out."
    out = run_with_stubs(
        tmp_path, section("journal"), {"journalctl": journalctl_stub(tmp_path, reason)}
    )
    assert reason in out
    assert "Failed to find cursor" not in out


def test_the_frontend_section_keeps_the_frontend_under_the_cursor_spam(tmp_path):
    crash = "medium-live-session[6250]: tuna-installer-xfce: configure_target: PermissionDenied"
    out = run_with_stubs(
        tmp_path,
        section("frontend"),
        {
            "journalctl": journalctl_stub(tmp_path, crash),
            "pgrep": "echo '7001 tuna-installer-xfce'",
            "coredumpctl": "echo 'No coredumps found.'",
        },
    )
    assert crash in out
    assert "7001 tuna-installer-xfce" in out
    assert "Failed to find cursor" not in out


def test_the_session_section_says_whether_the_installer_is_in_an_active_session(tmp_path):
    loginctl = (
        'case "$1" in\n'
        "list-sessions) echo '3 1000 liveuser seat0 tty1' ;;\n"
        "show-seat) echo 'ActiveSession=c1' ;;\n"
        "show-session) printf 'Id=%s\\nActive=no\\nRemote=no\\n' \"$2\" ;;\n"
        "esac"
    )
    out = run_with_stubs(
        tmp_path,
        section("session"),
        # $$ is a process that exists, so /proc has a cgroup to read.
        {"loginctl": loginctl, "pgrep": "echo $PPID"},
    )
    assert "ActiveSession=c1" in out
    assert "Id=3" in out and "Active=no" in out
    cgroup = Path("/proc/self/cgroup").read_text().splitlines()[0]
    assert cgroup in out


def test_the_restarts_section_says_whether_userspace_started_again(tmp_path):
    # Run 52987549899: userspace restarted after the first Install press, and
    # nothing in the record said what did it.
    stop = "[ 150.0] wolffish systemd[1]: Stopping Greeter daemon..."
    out = run_with_stubs(
        tmp_path,
        section("restarts"),
        {
            "journalctl": journalctl_stub(tmp_path, stop),
            "systemctl": "echo SoftRebootsCount=1",
            "stat": "echo '15:39:00 /run/greetd.run'",
        },
    )
    assert "SoftRebootsCount=1" in out
    assert "/run/greetd.run" in out
    assert stop in out


def test_the_fishermand_section_stays_last():
    # cap_sections and the #5285 record rely on it.
    assert run_e2e.DAEMON_SECTIONS[-1][0] == "fishermand"
