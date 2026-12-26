"""tunaOS#5280: stage 5 must give gtkgreet the user name before the password.

What shipped: on `yellowfin:xfce` (image-installer run 46775854481) the
installed greeter is gtkgreet, which opens on a user name entry
(usb-5-greeter.png: "Username:"). Stage 5 sent only the password and Enter for
any greeter other than GDM, DMS and a user list. gtkgreet took
`tunae2epassword25` as the user name and waited on "Password:"
(usb-5-login.png). The journal had no `pam_unix(greetd:auth)` line and no
session, so stage 6 failed with "no session of the user on a seat".

What the test holds: `log_in_at_greeter` drives a model of gtkgreet (user name
entry, then the password entry that PAM asks for) with a guest probe that lists
a running `gtkgreet`. The model logs in only with the account and its password.
A greeter that opens on a password entry still gets the password alone.

Falsification: behavioural. Remove the `greeter_asks_user_name` branch from
`log_in_at_greeter` and the gtkgreet model gets the user name
`tunae2epassword25` and no password, as in run 46775854481.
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


class GtkGreet:
    """gtkgreet's login: an entry for the user name, then one for each PAM prompt."""

    def __init__(self):
        self.typed, self.user, self.password = "", None, None

    def send_keys(self, *keys):
        for key in keys:
            if key != "ret":
                self.typed += key
            elif self.user is None:
                self.user, self.typed = self.typed, ""
            else:
                self.password, self.typed = self.typed, ""

    def run(self, *_commands):
        pass

    def logged_in(self):
        return self.user == run_e2e.E2E_USER and self.password == run_e2e.E2E_PASSWORD


class PasswordGreeter(GtkGreet):
    """A greeter that opens on the password entry of a chosen account."""

    def __init__(self):
        super().__init__()
        self.user = run_e2e.E2E_USER


# GREETER_PROBE output of the installed yellowfin:xfce guest: no GDM, the
# accounts, and the greeter processes greetd runs (cage hosts gtkgreet).
PROBE = (
    "inactive\n"
    "root:x:0:0:root:/root:/bin/bash\n"
    "greetd:x:975:975:greetd daemon:/var/lib/greetd:/sbin/nologin\n"
    "tester:x:1000:1000::/home/tester:/bin/bash\n"
    "--- processes\n"
    "systemd\ngreetd\ngreetd\ngreetd-session\ncage\ngtkgreet\nsshd\n"
)


def drive(monkeypatch, greeter, probe):
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, probe))
    run_e2e.log_in_at_greeter(Args(), lambda _name: None, greeter, None, [])
    return greeter


def test_gtkgreet_gets_the_user_name_then_the_password(monkeypatch):
    greeter = drive(monkeypatch, GtkGreet(), PROBE)
    assert greeter.user == run_e2e.E2E_USER, f"gtkgreet got the user name {greeter.user!r}"
    assert greeter.logged_in()


def test_a_greeter_on_a_password_entry_gets_the_password_alone(monkeypatch):
    # LightDM with its user list (bonito:xfce, run 47052226564: "tester" chosen,
    # the password entry focused). `ps -eo comm=` cuts the greeter's name to 15
    # characters. With greeter-hide-users=true LightDM asks for the user name
    # instead (tunaOS#5377).
    probe = PROBE.replace("gtkgreet\n", "lightdm\nlightdm-gtk-gre\n") + (
        "--- lightdm.conf\n[Seat:*]\ngreeter-session=lightdm-gtk-greeter\n"
    )
    assert drive(monkeypatch, PasswordGreeter(), probe).logged_in()


def test_the_probe_names_the_greeter_by_its_process_not_by_a_word_elsewhere():
    assert run_e2e.greeter_asks_user_name(PROBE)
    # An account named gtkgreet is not a running greeter.
    assert not run_e2e.greeter_asks_user_name(
        "inactive\ngtkgreet:x:976:976::/:/sbin/nologin\n--- processes\nsystemd\n"
    )
