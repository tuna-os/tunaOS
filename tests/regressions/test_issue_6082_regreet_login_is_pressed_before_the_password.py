"""tunaOS#6082: stage 5 must press Login in regreet before it types the password.

What shipped: brussels:xfce moved from GDM to greetd with regreet. In
image-installer run 51198760314 stage 5 typed the password while the screen was
blank (usb-5-greeter.png), and regreet then waited at its first page
(usb-5-login.png). regreet opens with the Login button focused and shows a
password entry only after Login. Stage 6 failed with "no session of the user on
a seat".

What the test holds: `log_in_at_greeter` waits until regreet runs, then logs in
to a model of regreet that drops every key typed before Login.

Falsification: behavioural. Remove the `regreet_is_up` branch from
`log_in_at_greeter` and the model never gets the password, as in that run.
"""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"


def load(name):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# run_e2e imports its sibling modules by name.
for _name in ("atspi_match", "qmp_input", "tree_dump", "stages", "ocr_fallback", "driver", "qmp_client", "proposed_hostname", "evidence_checks", "qemu_cmd", "guest_checks", "stage_walkers"):
    load(_name)
run_e2e = load("run_e2e")


class Args:
    ssh_port, ssh_key = 2222, "/dev/null"


class Regreet:
    """regreet 0.5.0: Enter presses Login, then the password entry has the focus."""

    def __init__(self):
        self.up, self.asking, self.typed, self.password = False, False, "", None

    def send_keys(self, *keys):
        for key in keys:
            if not self.up:
                continue
            if key != "ret":
                self.typed += key if self.asking else ""
            elif self.asking:
                self.password = self.typed
            else:
                self.asking = True

    def run(self, *_commands):
        pass


def probe(*greeter):
    return "\n".join(("inactive", "tester:x:1000:1000::/home/tester:/bin/bash", "--- processes",
                      "systemd", "greetd", *greeter, "--- lightdm.conf", ""))


def drive(monkeypatch, probes, up_after):
    """Log in at regreet, which starts to run and paint at probe number `up_after`."""
    greeter, seen = Regreet(), []

    def ssh_run(*_a, **_k):
        seen.append(1)
        greeter.up = len(seen) > up_after
        return 0, probes[min(len(seen), len(probes)) - 1]

    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)
    monkeypatch.setattr(run_e2e, "blank", lambda _png: not greeter.up)
    monkeypatch.setattr(run_e2e, "greeter_lists_users", lambda _png: False)
    monkeypatch.setattr(run_e2e, "pick_greeter_user", lambda *_a: None)
    run_e2e.log_in_at_greeter(Args(), lambda name: name, greeter, "5-greeter", [])
    return greeter, len(seen)


def test_login_is_pressed_before_the_password(monkeypatch):
    greeter, probes = drive(monkeypatch, [probe("weston", "regreet")], up_after=0)
    assert greeter.password == run_e2e.E2E_PASSWORD
    assert probes == 1


def test_the_login_waits_for_a_greeter_that_starts_late(monkeypatch):
    greeter, _ = drive(monkeypatch, [probe(), probe("weston"), probe("weston", "regreet")], up_after=2)
    assert greeter.password == run_e2e.E2E_PASSWORD


def test_another_greeter_does_not_wait(monkeypatch):
    # The greeter is not blank and is not regreet: the password goes in at once.
    _, probes = drive(monkeypatch, [probe("quickshell")], up_after=0)
    assert probes == 1
