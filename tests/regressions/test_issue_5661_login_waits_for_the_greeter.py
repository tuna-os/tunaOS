"""tunaOS#5661: the harness types the Snapper login only after a greeter exists.

image-installer run 50945174477 (snapper:gnome) failed first-boot-setup and
desktop-status with a blank screen after the login on both lanes. Stage 5
typed the password a fixed 40 s after SSH answered. In run 48900317732 the
same first boot had no greeter 120 s after SSH: snapd still loaded AppArmor
profiles. That the early keys caused the blank screen is suspected, not
proven. These tests hold that no key is sent before a greeter is on seat0.

Falsification: behavioral. Put the fixed 40 s back for snapper: cells and
test_the_login_waits_for_a_late_greeter and test_no_greeter_types_nothing
fail; let wait_for_greeter raise on an SSH timeout and
test_ssh_timeouts_are_not_ready fails; wait for a greeter on every cell and
test_other_cells_keep_the_fixed_wait fails; move the Snapper section behind
the display sections and test_the_snapper_section_is_first fails.
"""
import importlib.util
import subprocess
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"
GREETER = "c1 60578 gdm-greeter seat0 1200 greeter tty1 no -\n"
ROOT_ONLY = "28 0 root - 900 user - no -\n"
TESTER = "4 1000 tester seat0 2000 user tty2 no -\n"
IMAGE_USER = "2 1001 live seat0 1500 user tty1 no -\n"


class Guest:
    """A guest with a fake clock. `listing(now)` is what loginctl prints."""

    def __init__(self, module, monkeypatch, listing):
        self.now = 0.0
        self.listing = listing
        self.typed = []
        self.shots = []
        monkeypatch.setattr(module.time, "monotonic", lambda: self.now)
        monkeypatch.setattr(module.time, "sleep", self.sleep)
        monkeypatch.setattr(module, "ssh_run", self.ssh_run)
        monkeypatch.setattr(module, "blank", lambda _png: False)
        monkeypatch.setattr(module, "log_in_at_greeter", self.log_in)

    def sleep(self, seconds):
        self.now += seconds

    def ssh_run(self, _port, _key, command, user="liveuser", timeout=120):
        if command.startswith("loginctl list-sessions"):
            return 0, TESTER if self.typed else self.listing(self.now)
        if command.startswith("loginctl terminate-session"):
            self.listing = lambda _now: GREETER
        return 0, "report"

    def log_in(self, *_args):
        self.typed.append(self.now)

    def shot(self, name):
        self.shots.append(name)
        return f"{name}.png"


@pytest.fixture
def run_e2e(monkeypatch):
    monkeypatch.syspath_prepend(str(E2E))
    spec = importlib.util.spec_from_file_location("run_e2e_5661_greeter", E2E / "run_e2e.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # A clock of its own: the fake one must not reach pytest.
    module.time = types.SimpleNamespace(**vars(module.time))
    return module


def arguments(cell="snapper:gnome"):
    return types.SimpleNamespace(cell=cell, ssh_port=2222, ssh_key="id")


def login(module, guest, cell="snapper:gnome"):
    return module.installer_account_login(arguments(cell), guest.shot, None, "proof")


def test_the_login_waits_for_a_late_greeter(run_e2e, monkeypatch):
    guest = Guest(run_e2e, monkeypatch, lambda now: GREETER if now >= 300 else ROOT_ONLY)
    result = login(run_e2e, guest)
    assert len(guest.typed) == 1 and guest.typed[0] >= 320
    assert result["status"] == "pass"
    assert result["greeter-wait"]["greeter"] is True
    assert 300 <= result["greeter-wait"]["seconds"] <= 310


def test_the_login_does_not_use_a_black_greeter_picture(run_e2e, monkeypatch):
    guest = Guest(run_e2e, monkeypatch, lambda _now: GREETER)
    monkeypatch.setattr(run_e2e, "blank", lambda _png: guest.shots.count("5-greeter") < 3)
    login(run_e2e, guest)
    assert guest.shots.count("5-greeter") == 3


def test_ssh_timeouts_are_not_ready(run_e2e, monkeypatch):
    def listing(now):
        if now < 60:
            raise subprocess.TimeoutExpired("ssh", 30)
        return GREETER

    Guest(run_e2e, monkeypatch, listing)
    wait = run_e2e.wait_for_greeter(arguments())
    assert wait["ready"] and wait["seconds"] >= 60


def test_no_greeter_types_nothing(run_e2e, monkeypatch):
    guest = Guest(run_e2e, monkeypatch, lambda _now: ROOT_ONLY)
    result = login(run_e2e, guest)
    assert guest.typed == []
    assert result["status"] == "fail"
    assert result["greeter-wait"]["ready"] is False and result["greeter-wait"]["greeter"] is False
    assert result["greeter-wait"]["seconds"] >= 900
    assert str(result["greeter-wait"]["seconds"]) in result["error"]
    assert result["blank-diagnosis"] == "report"


def test_a_session_of_the_image_is_ready_and_is_left(run_e2e, monkeypatch):
    guest = Guest(run_e2e, monkeypatch, lambda _now: IMAGE_USER)
    result = login(run_e2e, guest)
    assert guest.listing(0) == GREETER, "the image's own session was not terminated"
    assert len(guest.typed) == 1
    assert result["greeter-wait"]["ready"] is True and result["greeter-wait"]["greeter"] is False


def test_other_cells_keep_the_fixed_wait(run_e2e, monkeypatch):
    guest = Guest(run_e2e, monkeypatch, lambda _now: ROOT_ONLY)
    result = login(run_e2e, guest, cell="bonito:kde")
    assert guest.typed == [40]
    assert guest.shots.count("5-greeter") == 1
    assert "greeter-wait" not in result


@pytest.mark.parametrize("row,want", [
    (GREETER, True),
    ("c1 60578 gnome-initial-setup seat0 1200 greeter tty1 no -", True),
    ("c1 42 gdm seat0 tty1", True),
    ("c1 990 sddm seat0 898 greeter tty1 yes -", True),
    ("c1 990 lightdm seat0 898 greeter tty7 yes -", True),
    (ROOT_ONLY, False),
    ("3 990 gdm - 898 manager - no -", False),
    (TESTER, False),
    ("", False),
])
def test_greeter_rows(run_e2e, row, want):
    assert run_e2e.greeter_on_seat(row) is want


def test_the_snapper_section_is_first(run_e2e):
    """Run the diagnosis in a shell on a stand-in for a Snapper system."""
    marker = "/usr/share/snapper"
    script = run_e2e.DESKTOP_DIAG
    assert marker in script

    def headings(directory):
        # Nothing of the host is read: every program is a function that prints nothing.
        stubs = "".join(f"{name}() {{ :; }}; " for name in (
            "timeout", "journalctl", "loginctl", "cat", "ls", "getent", "as_user"))
        out = subprocess.run(
            ["bash", "-c", stubs + script.replace(marker, str(directory))],
            capture_output=True, text=True, check=False).stdout
        return [line for line in out.splitlines() if line.startswith("--- ")]

    assert headings(ROOT)[0] == "--- snapper"
    assert "--- snapper" not in headings(ROOT / "no-such-directory")


def test_a_slow_snapd_does_not_lose_the_whole_diagnosis(run_e2e, monkeypatch):
    """Every bounded command may use its limit before the SSH command ends."""
    given = []

    def ssh_run(_port, _key, command, user="liveuser", timeout=120):
        given.append((command, timeout))
        return 0, ""

    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)
    run_e2e.desktop_diagnosis(arguments())
    command, timeout = given[0]
    assert timeout >= 20 * command.count("timeout 20 ")
