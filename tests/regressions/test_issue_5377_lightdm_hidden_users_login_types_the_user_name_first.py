"""tunaOS#5377: stage 5 gives LightDM the user name first when its greeter hides the users.

What shipped: on `flounder:xfce` and `flounder-sid:xfce` (image-installer run
47052226564) Debian's `/usr/share/lightdm/lightdm.conf.d/01_debian.conf` sets
`greeter-hide-users=true`. lightdm-gtk-greeter then opens on an empty user name
entry above the password entry (usb-5-greeter.png). Stage 5 sent the password
and Enter: lightdm.log read "Greeter start authentication for
tunae2epassword25" (usb-5-login.png), no session started, and stages 6 and 7
failed. `USER_NAME_GREETERS` named gtkgreet only, and `ps -eo comm=` cuts
lightdm-gtk-greeter to `lightdm-gtk-gre`, so no name list could match it.

What the test holds: `log_in_at_greeter` decides from the guest's LightDM
configuration (GREETER_PROBE). With Debian's configuration the model of the
greeter gets the user name, then the password. With Fedora's configuration
(bonito:xfce, same run: a user list with "tester" chosen and the password entry
focused) it gets the password alone. A later file that sets the key to false
wins, as in LightDM.

Falsification: behavioural. Restore `greeter_asks_user_name` to the name match
on `USER_NAME_GREETERS = ("gtkgreet",)` and the Debian model gets the user name
`tunae2epassword25`, as in run 47052226564.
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


for _name in ("atspi_match", "qmp_input", "tree_dump", "stages", "ocr_fallback", "driver", "qmp_client", "proposed_hostname", "evidence_checks", "qemu_cmd", "guest_checks", "stage_walkers"):
    load(_name)
run_e2e = load("run_e2e")


class Args:
    ssh_port, ssh_key = 2222, "/dev/null"


class HiddenUsersGreeter:
    """lightdm-gtk-greeter with greeter-hide-users=true: user name entry, then password."""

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


class UserListGreeter(HiddenUsersGreeter):
    """lightdm-gtk-greeter with its user list: the account is chosen, the password entry has the focus."""

    def __init__(self):
        super().__init__()
        self.user = run_e2e.E2E_USER


# The text of GREETER_PROBE on the installed flounder:xfce guest of run
# 47052226564: no GDM, the accounts, the processes (comm is cut to 15
# characters), and the LightDM files in load order (login diagnostics).
DEBIAN_PROBE = (
    "inactive\n"
    "root:x:0:0:root:/root:/bin/bash\n"
    "lightdm:x:103:110:Light Display Manager:/var/lib/lightdm:/bin/false\n"
    "tester:x:1000:1000::/home/tester:/bin/bash\n"
    "--- processes\n"
    "systemd\nlightdm\nXorg\nlightdm\nlightdm-gtk-gre\nsshd\n"
    "--- lightdm.conf\n"
    "[Seat:*]\n"
    "greeter-session=lightdm-greeter\n"
    "greeter-hide-users=true\n"
    "session-wrapper=/etc/X11/Xsession\n"
    "[LightDM]\n[Seat:*]\n[XDMCPServer]\n[VNCServer]\n"
)

# bonito:xfce of the same run: Fedora's files do not set the key.
FEDORA_PROBE = DEBIAN_PROBE.split("--- lightdm.conf")[0] + (
    "--- lightdm.conf\n"
    "[Seat:*]\nuser-session=xfce\n[Seat:*]\nallow-guest=false\n"
    "[Seat:*]\ngreeter-session=lightdm-gtk-greeter\n"
)


def drive(monkeypatch, greeter, probe):
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, probe))
    run_e2e.log_in_at_greeter(Args(), lambda _name: None, greeter, None, [])
    return greeter


def test_debian_lightdm_gets_the_user_name_then_the_password(monkeypatch):
    greeter = drive(monkeypatch, HiddenUsersGreeter(), DEBIAN_PROBE)
    assert greeter.user == run_e2e.E2E_USER, f"LightDM got the user name {greeter.user!r}"
    assert greeter.logged_in()


def test_lightdm_with_its_user_list_gets_the_password_alone(monkeypatch):
    assert drive(monkeypatch, UserListGreeter(), FEDORA_PROBE).logged_in()


def test_the_last_file_that_sets_the_key_wins():
    # /etc/lightdm/lightdm.conf is read after Debian's file.
    probe = DEBIAN_PROBE + "[Seat:*]\ngreeter-hide-users=false\n"
    assert not run_e2e.greeter_asks_user_name(probe)


def test_the_key_counts_only_in_a_seat_section_and_only_with_lightdm_running():
    other = DEBIAN_PROBE.split("--- lightdm.conf")[0] + "--- lightdm.conf\n[XDMCPServer]\ngreeter-hide-users=true\n"
    assert not run_e2e.greeter_asks_user_name(other)
    no_lightdm = DEBIAN_PROBE.replace("lightdm\n", "sddm\n").replace("lightdm-gtk-gre\n", "")
    assert not run_e2e.greeter_asks_user_name(no_lightdm)
