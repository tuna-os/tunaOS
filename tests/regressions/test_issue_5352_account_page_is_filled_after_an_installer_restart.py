"""The walk fills the account page every time it shows it (tunaOS#5352).

Run 53036475043 (wolffish:xfce, USB and CD): the installer started again twice
during the walk. On the third account page every entry stayed empty and Next
stayed off, because the count of typings per entry outlived the installer.

Falsification: behavioural. A fake installer that starts again drives the real
walk_native and Qmp.send_keys; with stage_walkers.py and qmp_client.py as they
were before cd5faccac, the first four tests fail. Every desktop's medium now
has our installer on Rune, so the restart is also walked with its tree.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "installer-e2e"))

import qmp_client
import stage_walkers as walkers
from atspi_match import Page

ON = ["showing", "sensitive"]
ENTRIES = {"0.1": "Confirm password", "0.2": "Password", "0.3": "Username"}
WANT = {
    "0.1": walkers.E2E_PASSWORD,
    "0.2": walkers.E2E_PASSWORD,
    "0.3": walkers.E2E_USER,
}


class Installer:
    """Start, account, confirm. Install starts it again `restarts` times.

    The entries report no text, so only Next says what they hold. A key goes
    to the focused entry and is added to it, unless ctrl-a selected it all.
    """

    poll_interval = 0

    def __init__(self, restarts, focus_moves=True):
        self.restarts, self.focus_moves = restarts, focus_moves
        self.page, self.focused, self.selected = "start", None, False
        self.text = dict.fromkeys(ENTRIES, "")
        self.last_nodes = []

    def dump(self, _app):
        if self.page == "account":
            nodes = [
                {
                    "role": "text",
                    "name": name,
                    "path": path,
                    "states": ON + (["focused"] if path == self.focused else []),
                }
                for path, name in ENTRIES.items()
            ]
            states = ON if self.text == WANT else ["showing"]
        else:
            nodes, states = [], ON
        name = "Install" if self.page == "confirm" else "Next"
        return [*nodes, {"role": "push button", "name": name, "path": "0.9", "states": states}]

    def poll(self, app):
        self.last_nodes = self.dump(app)
        return Page.PROGRESS if self.page == "progress" else Page.NEXT

    def press(self, _app, _node):
        if self.page == "start":
            self.page = "account"
        elif self.page == "account":
            self.page = "confirm"
        elif self.restarts:
            self.restarts -= 1
            self.page, self.focused = "start", None
            self.text = dict.fromkeys(ENTRIES, "")
        else:
            self.page = "progress"

    def act(self, _app, verb, node, *words):
        if verb == "settext":
            self.text[node["path"]] = words[0]
        elif verb == "focus" and self.focus_moves:
            self.focused, self.selected = node["path"], False
        return True

    def keys(self, *keys):
        for key in keys:
            if key == ("ctrl", "a"):
                self.selected = True
                continue
            if self.focused is None:
                continue
            if self.selected:
                self.text[self.focused], self.selected = "", False
            self.text[self.focused] += key


class RuneInstaller(Installer):
    """Our installer on Rune: it names its application, takes no text over
    AT-SPI for a password, and reports no text. `typed` is each value it got.

    With `busy`, the filled account page shows its entries insensitive for
    one read.
    """

    def __init__(self, restarts, busy=False):
        super().__init__(restarts)
        self.busy, self.typed = busy, []

    def dump(self, app):
        nodes = super().dump(app)
        for node in nodes:
            if node["path"] in ("0.1", "0.2"):
                node["role"] = "password text"
        if self.busy and self.page == "account" and self.text == WANT:
            self.busy = False
            for node in nodes:
                node["states"] = ["showing"]
        return [{"role": "application", "name": "bootc-installer-xfce", "path": "0", "states": []}, *nodes]

    def act(self, app, verb, node, *words):
        if verb == "settext":
            if node["role"] == "password text":
                return False
            self.typed.append(node["path"])
        return super().act(app, verb, node, *words)

    def keys(self, *keys):
        self.typed.append(self.focused)
        super().keys(*keys)


def walk(installer):
    walkers.walk_native(
        installer, "org.tunaos.InstallerXfce", lambda _n: None, installer.act,
        installer.keys, lambda _n: None, max_steps=20, timeout=2,
    )


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(walkers.time, "sleep", lambda _s: None)


def test_the_account_page_is_filled_after_each_restart():
    installer = Installer(restarts=4)
    walk(installer)
    assert installer.page == "progress"


@pytest.mark.parametrize("restarts", [1, 2])
def test_rune_entries_are_typed_once_per_visit_of_the_account_page(restarts):
    installer = RuneInstaller(restarts)
    walk(installer)
    assert installer.page == "progress"
    assert sorted(installer.typed) == sorted(list(ENTRIES) * (restarts + 1))


def test_rune_entries_are_not_typed_again_while_the_page_is_busy():
    installer = RuneInstaller(restarts=0, busy=True)
    walk(installer)
    assert installer.page == "progress"
    assert sorted(installer.typed) == sorted(ENTRIES)


def test_the_keyboard_replaces_what_an_entry_holds():
    installer = Installer(restarts=0)
    # settext leaves something else behind, so the keyboard has to mend it.
    act = installer.act

    def bad_settext(app, verb, node, *words):
        return act(app, verb, node, *(["x"] if verb == "settext" else words))

    installer.act = bad_settext
    walk(installer)
    assert installer.page == "progress"


def test_nothing_is_typed_when_the_focus_does_not_move():
    installer = Installer(restarts=0, focus_moves=False)
    installer.focused = "0.3"
    installer.act = lambda _app, verb, _node, *_w: verb != "settext"
    with pytest.raises(walkers.DriverError):
        walk(installer)
    # Only its own value reaches the entry that already had the focus.
    assert installer.text["0.3"] in ("", walkers.E2E_USER)
    assert installer.text["0.1"] == installer.text["0.2"] == ""


def test_a_chord_is_one_qmp_command():
    sent = []
    qmp = object.__new__(qmp_client.Qmp)
    qmp.run = sent.append
    qmp.send_keys(("ctrl", "a"))
    assert [k["data"] for k in sent[0]["arguments"]["keys"]] == ["ctrl", "a"]
