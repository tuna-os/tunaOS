"""tunaOS#5661: the Snapper diagnosis shows why the greeter session ends.

In image-installer run 51566245507 (snapper:gnome) GDM started the greeter 12
times on each lane, each session closed within a second ("Session never
registered") and GDM gave up. The record had only the `-u gdm` journal, which
does not hold what the greeter's own processes logged. `snap changes` stood
ahead of that journal, and audit lines filled the login summary and the
session section. These tests run the guest commands with stand-in programs.

Falsification: behavioral. Put `snap changes` or `snap list` ahead of the gdm
journal or drop the seat0 section and test_gdm_and_seat0_come_first fails;
drop the greeter section and test_the_greeter_section_holds_what_it_logged
fails; drop an audit filter and test_audit_lines_do_not_fill_the_summary or
test_the_greeter_section_holds_what_it_logged fails; drop seat0-before-login
and test_the_record_says_who_held_seat0_when_the_login_was_typed fails.
"""
import importlib.util
import subprocess
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"

AUDIT = [
    "[  982.8] h audit[98141]: AUDIT1105 pid=98141 msg='op=PAM:session_open'",
    "[  982.9] h kernel: audit: type=1103 audit(1798113512.507:1): msg='op=PAM:setcred grantors=pam_faillock'",
]
JOURNAL = [
    "[  670.0] h gdm3[1]: before the greeter",
    ("[  671.7] h gdm-session-worker[2]: pam_unix(gdm-launch-environment:session): "
    "session opened for user gdm-greeter(uid=60578)"),
    '[  671.8] h audit[3]: AVC apparmor="STATUS" operation="profile_replace" name="snap.ubuntu-desktop-session.x"',
    '[  671.9] h audit[4]: AVC apparmor="DENIED" operation="open" profile="gdm" name="/the/denied/file"',
    "[  672.0] h gnome-session-binary[5]: the greeter says why",
    ("[  672.2] h gdm-session-worker[2]: pam_unix(gdm-launch-environment:session): "
    "session closed for user gdm-greeter"),
    "[  672.3] h gdm3[1]: Gdm: GdmDisplay: Session never registered, failing",
    *[f"[  700.{n:02}] h later[6]: much later {n}" for n in range(40)],
]


@pytest.fixture
def run_e2e(monkeypatch):
    monkeypatch.syspath_prepend(str(E2E))
    spec = importlib.util.spec_from_file_location("run_e2e_5661_diag", E2E / "run_e2e.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_guest(command, tmp_path, journal):
    """Run a guest command in a shell where only stand-in programs answer."""
    (tmp_path / "journal").write_text("\n".join(journal) + "\n")
    stubs = {
        "journalctl": f"cat {tmp_path}/journal",
        "loginctl": "echo 'c2 60579 gdm-greeter seat0 1300 greeter tty1 no -'; echo '28 0 root - 9 user - no -'",
        "snap": "echo \"1 Done today at 11:18 UTC - Regenerate security profiles ($*)\"",
        "systemctl": "echo active",
        "getent": "echo 'tester:x:1000:1000::/home/tester:/bin/bash'",
        "ls": "echo drwx",
        "busctl": ":",
    }
    for name, body in stubs.items():
        stub = tmp_path / name
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(0o755)
    # The diagnosis runs only where this directory is.
    command = command.replace("[ -d /usr/share/snapper ]", "true")
    return subprocess.run(
        ["bash", "-c", f'PATH="{tmp_path}:$PATH"; {command}'],
        capture_output=True, text=True, check=True).stdout


def test_gdm_and_seat0_come_first(run_e2e, tmp_path):
    out = run_guest(run_e2e.SNAPPER_DIAG, tmp_path, JOURNAL)
    first_snap = min(out.index("== snap changes"), out.index("== snap list"), out.index("== profile"))
    assert out.index("c2 60579 gdm-greeter seat0") < first_snap
    assert out.index("Session never registered") < first_snap
    assert "28 0 root" not in out
    assert out.index("c2 60579 gdm-greeter seat0") < 1500
    assert out.index("Session never registered") < 1500


def test_the_greeter_section_holds_what_it_logged(run_e2e, tmp_path):
    out = run_guest(run_e2e.SNAPPER_DIAG, tmp_path, JOURNAL)
    greeter = out.split("== greeter", 1)[1].split("\n== ", 1)[0]
    assert "the greeter says why" in greeter
    assert "/the/denied/file" in greeter
    assert 'apparmor="STATUS"' not in greeter
    assert "before the greeter" not in greeter and "much later 39" not in greeter


def test_the_profile_series_is_counted(run_e2e, tmp_path):
    out = run_guest(run_e2e.SNAPPER_DIAG, tmp_path, JOURNAL)
    series = out.split("== profile", 1)[1].split("\n== ", 1)[0]
    assert "count: 1" in series and "today at 11:18" in series


def test_audit_lines_do_not_fill_the_summary(run_e2e, tmp_path):
    journal = ["[ 1.0] h gdm3[1]: Gdm: GdmDisplay: Session never registered", *AUDIT * 10]
    out = run_guest(run_e2e.LOGIN_SUMMARY, tmp_path, journal)
    assert "Session never registered" in out
    assert "AUDIT1105" not in out and "type=1103" not in out


@pytest.mark.parametrize("listing,holder", [
    ("c2 60579 gdm-greeter seat0 1300 greeter tty1 no -\n", "gdm-greeter"),
    ("28 0 root - 900 user - no -\n", "nobody"),
])
def test_the_record_says_who_held_seat0_when_the_login_was_typed(run_e2e, monkeypatch, listing, holder):
    monkeypatch.setattr(run_e2e, "time", types.SimpleNamespace(sleep=lambda _s: None, monotonic=lambda: 0.0))
    monkeypatch.setattr(run_e2e, "wait_for_greeter", lambda _a: {"ready": True, "wizard": False, "seconds": 1})
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, listing))
    monkeypatch.setattr(run_e2e, "blank", lambda _png: False)
    monkeypatch.setattr(run_e2e, "log_in_at_greeter", lambda *_a: None)
    monkeypatch.setattr(run_e2e, "login_summary", lambda *_a: "summary")
    monkeypatch.setattr(run_e2e, "login_diagnostics", lambda *_a: "report")
    args = types.SimpleNamespace(cell="snapper:gnome", ssh_port=1, ssh_key="id")
    result = run_e2e.installer_account_login(args, lambda name: f"{name}.png", None, "proof")
    assert result["seat0-before-login"] == holder
