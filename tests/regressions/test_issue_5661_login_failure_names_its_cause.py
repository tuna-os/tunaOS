"""tunaOS#5661: a Snapper login that starts no session names its cause.

image-installer run 51070249252 (snapper:gnome) waited for a greeter and
still ended both lanes with no session of the user on a seat, and with a
picture that was not blank. The record did not say why. GDM's
`gnome-initial-setup` session (the first-boot wizard) has the class
`greeter`, so the harness took it for a login greeter and typed a password
into it. These tests hold that the wizard is told apart and gets no key, and
that a login without a session records an error and a login summary.

Falsification: behavioral. Accept the wizard as a greeter in wait_for_greeter
and test_the_wizard_gets_no_key_and_is_named fails; drop the grace period and
test_a_wizard_that_a_greeter_replaces_still_logs_in fails; drop the error or
the summary of an unseated login and test_an_unseated_login_names_its_cause
fails; remove a `cut` from the shadow line and
test_the_summary_never_prints_a_password_hash fails; let the collection raise
and test_an_ssh_timeout_does_not_raise fails; summarise every cell and
test_other_cells_are_unchanged fails.
"""
import importlib.util
import subprocess
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"
GREETER = "c2 60579 gdm-greeter seat0 1300 greeter tty1 no -\n"
WIZARD = "c1 60578 gnome-initial-setup seat0 1200 greeter tty1 no -\n"
ROOT_ONLY = "28 0 root - 900 user - no -\n"
TESTER = "4 1000 tester seat0 2000 user tty2 no -\n"


class Guest:
    """A guest with a fake clock. `listing(now)` is what loginctl prints."""

    def __init__(self, module, monkeypatch, listing, after_login=TESTER, account=True, dark=False):
        self.module = module
        self.now = 0.0
        self.listing = listing
        self.after_login = after_login
        self.account = account
        self.collection_times_out = False
        self.typed = []
        self.shots = []
        self.commands = []
        monkeypatch.setattr(module.time, "monotonic", lambda: self.now)
        monkeypatch.setattr(module.time, "sleep", self.sleep)
        monkeypatch.setattr(module, "ssh_run", self.ssh_run)
        monkeypatch.setattr(module, "blank", lambda _png: dark and bool(self.typed))
        monkeypatch.setattr(module, "log_in_at_greeter", lambda *_args: self.typed.append(self.now))
        monkeypatch.setattr(module.ocr_fallback, "ocr_available", lambda: False)

    def sleep(self, seconds):
        self.now += seconds

    def ssh_run(self, _port, _key, command, user="liveuser", timeout=120):
        self.commands.append(command)
        if command.startswith("loginctl list-sessions"):
            return 0, self.after_login if self.typed else self.listing(self.now)
        if self.collection_times_out:
            raise subprocess.TimeoutExpired("ssh", timeout)
        if command == self.module.ACCOUNT_PROBE:
            return (0, "tester:x:1000:1000::/home/tester:/bin/bash\n") if self.account else (2, "")
        return 0, "the summary" if command == self.module.LOGIN_SUMMARY else "report"

    def shot(self, name):
        self.shots.append(name)
        return f"{name}.png"

    def login(self, cell="snapper:gnome"):
        args = types.SimpleNamespace(cell=cell, ssh_port=2222, ssh_key="id")
        return self.module.installer_account_login(args, self.shot, None, "proof")


@pytest.fixture
def run_e2e(monkeypatch):
    monkeypatch.syspath_prepend(str(E2E))
    spec = importlib.util.spec_from_file_location("run_e2e_5661_cause", E2E / "run_e2e.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # A clock of its own: the fake one must not reach pytest.
    module.time = types.SimpleNamespace(**vars(module.time))
    return module


@pytest.mark.parametrize("account,words", [(True, "exists"), (False, "does not exist")])
def test_the_wizard_gets_no_key_and_is_named(run_e2e, monkeypatch, account, words):
    guest = Guest(run_e2e, monkeypatch, lambda now: WIZARD if now >= 200 else ROOT_ONLY, account=account)
    result = guest.login()
    assert guest.typed == []
    assert "5-greeter" in guest.shots and "5-login" not in guest.shots
    assert result["status"] == "fail"
    assert "wizard" in result["error"] and "gnome-initial-setup" in result["error"]
    assert result["error"].endswith(words)
    assert result["greeter-wait"]["seat0-user"] == "gnome-initial-setup"
    assert 260 <= result["greeter-wait"]["seconds"] < 300
    assert result["login-summary"] == "the summary"
    assert result["login-diagnostics"] == "report"


def test_a_wizard_that_a_greeter_replaces_still_logs_in(run_e2e, monkeypatch):
    # The wizard appears just before the end of the whole wait: its grace period still counts.
    late = run_e2e.GREETER_TIMEOUT - 10

    def listing(now):
        if now < late:
            return ROOT_ONLY
        return WIZARD if now < late + 40 else GREETER

    guest = Guest(run_e2e, monkeypatch, listing)
    result = guest.login()
    assert len(guest.typed) == 1
    assert result["status"] == "pass"
    assert result["greeter-wait"]["greeter"] is True
    assert result["greeter-wait"]["seat0-user"] == "gdm-greeter"
    assert "error" not in result and "login-summary" not in result


def test_a_greeter_next_to_a_closing_wizard_is_a_greeter(run_e2e, monkeypatch):
    guest = Guest(run_e2e, monkeypatch, lambda _now: WIZARD + GREETER)
    assert guest.login()["status"] == "pass"
    assert len(guest.typed) == 1


def test_ssh_timeouts_do_not_hide_the_wizard(run_e2e, monkeypatch):
    def listing(now):
        if now >= 20:
            raise subprocess.TimeoutExpired("ssh", 30)
        return WIZARD

    guest = Guest(run_e2e, monkeypatch, listing)
    result = guest.login()
    assert guest.typed == []
    assert "wizard" in result["error"]


@pytest.mark.parametrize("account,words", [(True, "exists"), (False, "does not exist")])
def test_an_unseated_login_names_its_cause(run_e2e, monkeypatch, account, words):
    guest = Guest(run_e2e, monkeypatch, lambda _now: GREETER, after_login=GREETER, account=account)
    result = guest.login()
    assert len(guest.typed) == 1
    assert result["status"] == "unverified"
    assert "gdm-greeter" in result["error"] and result["error"].endswith(words)
    assert result["login-summary"] == "the summary"
    assert result["login-diagnostics"] == "report"


def test_a_blank_unseated_login_keeps_both_facts(run_e2e, monkeypatch):
    guest = Guest(run_e2e, monkeypatch, lambda _now: GREETER, after_login=ROOT_ONLY, dark=True)
    result = guest.login()
    assert result["status"] == "fail"
    assert "blank" in result["error"] and "nobody" in result["error"]
    assert result["blank-diagnosis"] == "report" and result["login-summary"] == "the summary"


def test_an_ssh_timeout_does_not_raise(run_e2e, monkeypatch):
    for listing in (GREETER, WIZARD):
        guest = Guest(run_e2e, monkeypatch, lambda _now, row=listing: row, after_login=GREETER)
        guest.collection_times_out = True
        result = guest.login()
        assert "could not be checked" in result["error"]
        assert "no answer" in result["login-summary"]


def test_a_failed_ocr_does_not_raise(run_e2e, monkeypatch):
    guest = Guest(run_e2e, monkeypatch, lambda _now: GREETER, after_login=GREETER)
    monkeypatch.setattr(run_e2e.ocr_fallback, "ocr_available", lambda: True)

    def words(png, **_kwargs):
        if png == "5-greeter.png":
            raise subprocess.CalledProcessError(1, "ffmpeg")
        return [("Sorry,", 0, 0, 1, 1)] * 100

    monkeypatch.setattr(run_e2e.ocr_fallback, "words", words)
    lines = guest.login()["login-summary"].splitlines()
    assert next(line for line in lines if line.startswith("5-greeter")).startswith("5-greeter words: not read")
    read = next(line for line in lines if line.startswith("5-login words: "))
    assert read.startswith("5-login words: sorry, sorry,")
    assert len(read) == len("5-login words: ") + 200


def test_other_cells_are_unchanged(run_e2e, monkeypatch):
    guest = Guest(run_e2e, monkeypatch, lambda _now: WIZARD, after_login=GREETER)
    result = guest.login("bonito:kde")
    assert guest.typed == [40]
    assert result["status"] == "unverified"
    assert set(result) == {"id", "note", "guest", "status", "login-diagnostics"}
    assert not {run_e2e.LOGIN_SUMMARY, run_e2e.ACCOUNT_PROBE} & set(guest.commands)


def run_summary(run_e2e, tmp_path, programs):
    """Run the summary command in a shell where only stand-in programs answer."""
    for name in ("loginctl", "getent", "ls", "busctl", "journalctl"):
        stub = tmp_path / name
        stub.write_text("#!/bin/sh\n" + programs.get(name, ":") + "\n")
        stub.chmod(0o755)
    out = subprocess.run(
        ["bash", "-c", f'PATH="{tmp_path}:$PATH"; {run_e2e.LOGIN_SUMMARY}'],
        capture_output=True, text=True, check=True).stdout
    return out


def test_the_summary_never_prints_a_password_hash(run_e2e, tmp_path):
    digest = "$y$j9T$abcdefghijkl$MNOPQRSTUVWXYZ0123456789"
    out = run_summary(run_e2e, tmp_path, {
        "getent": f"case $1 in shadow) echo 'tester:{digest}:20000:0:99999:7:::';; "
                  "*) echo 'tester:x:1000:1000::/home/tester:/bin/bash';; esac"})
    assert "password type: $y$j\n" in out
    assert "j9T" not in out and "abcdefghijkl" not in out
    assert "tester:x:1000:1000::/home/tester:/bin/bash" in out


def test_the_summary_bounds_and_filters_the_journal(run_e2e, tmp_path):
    out = run_summary(run_e2e, tmp_path, {
        "loginctl": f"printf '%s' '{ROOT_ONLY}{GREETER}'",
        "journalctl": "echo 'gdm-password][9]: pam_unix(gdm-password:auth): authentication failure'; "
                      "echo \"gdm: $(printf 'x%.0s' $(seq 500))\"; echo 'kernel: unrelated'; "
                      "echo 'sshd-session[7]: pam_unix(sshd:session): session opened for user root'"})
    assert out.startswith("seat0: c2 60579 gdm-greeter seat0"), "the sessions are first"
    assert "authentication failure" in out
    assert "sshd" not in out and "unrelated" not in out and "28 0 root" not in out
    assert max(len(line) for line in out.splitlines() if "xxx" in line) <= 200 + len("journal, newest first: ")


def test_every_guest_command_is_bounded(run_e2e, monkeypatch):
    given = []

    def ssh_run(_port, _key, command, user="liveuser", timeout=120):
        given.append((command, timeout))
        return 0, ""

    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)
    run_e2e.login_summary(types.SimpleNamespace(ssh_port=2222, ssh_key="id"), {})
    command, timeout = given[0]
    for program in ("loginctl", "getent", "ls -ld", "busctl", "journalctl"):
        assert command.count(program) == command.count(f"timeout 20 {program}") > 0
    assert timeout >= 20 * command.count("timeout 20 ")
