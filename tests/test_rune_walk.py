"""The decisions of the Rune installer walker (tunaOS#6612).

Node lists stand for AT-SPI dumps of the pages of tuna-os/installer's
shared/wizard: the walker must fill the account, choose the 64 GiB target and
not the other disks, and never press past a question that is still counting.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/installer-e2e"))
import rune_walk

ON = ["showing", "sensitive"]
OFF = ["showing"]


def node(name, role="button", path="0.0", states=ON, text=""):
    return {"name": name, "role": role, "path": path, "states": states, "text": text, "description": ""}


def act(nodes, memo=None):
    action = rune_walk.next_action(nodes, set() if memo is None else memo)
    return action[0], action[1]["name"] if len(action) > 1 and isinstance(action[1], dict) else None


def test_welcome_presses_the_suggested_button_not_try():
    nodes = [node("Credits", path="0.1"), node("Try TunaOS", path="0.2"), node("Get started", path="0.3")]
    assert act(nodes) == ("press", "Get started")


def test_an_insensitive_next_is_waited_for():
    assert act([node("Back", path="0.1"), node("Next", path="0.2", states=OFF)]) == ("wait", None)


def test_the_target_disk_is_chosen_by_its_row_then_next():
    nodes = [
        node("Virtio disk, 34.4 GB · virtio · /dev/vdc", "list item", "0.1"),
        node("Virtio disk, 68.7 GB · virtio · /dev/vda", "list item", "0.2"),
        node("Next", path="0.3"),
    ]
    memo = set()
    action = rune_walk.next_action(nodes, memo)
    assert (action[0], action[1]["path"]) == ("press", "0.2")
    assert act(nodes, memo) == ("press", "Next")


def test_no_encryption_is_chosen():
    nodes = [node("No encryption", "list item", "0.1"), node("Passphrase", "list item", "0.2"), node("Next", path="0.3")]
    assert act(nodes) == ("press", "No encryption")


def test_the_account_is_typed_once_then_the_install_begins():
    nodes = [
        node("Full name", "entry", "0.1"),
        node("Username", "entry", "0.2"),
        node("Password", "password text", "0.3"),
        node("Confirm password", "password text", "0.4"),
        node("Computer name", "entry", "0.5", text="tunaos"),
        node("Show passwords", path="0.6"),
        node("Install", path="0.7"),
    ]
    memo, typed = set(), []
    while True:
        action = rune_walk.next_action(nodes, memo)
        if action[0] != "type":
            break
        typed.append((action[1]["name"], action[2]))
    assert typed == [
        ("Full name", "Rune Test"),
        ("Username", "runetest"),
        ("Password", "e2e-password"),
        ("Confirm password", "e2e-password"),
    ]
    assert action[1]["name"] == "Install"


@pytest.mark.parametrize("states, want", [(OFF, ("wait", None)), (ON, ("press", "Erase everything"))])
def test_the_question_before_the_erase_wins_over_the_page_behind_it(states, want):
    nodes = [
        node("Install", path="0.1"),
        node("Back", path="0.2.0"),
        node("Erase everything", path="0.2.1", states=states),
    ]
    assert act(nodes) == want


def test_progress_is_waited_on():
    nodes = [node("Writing", "progress bar", "0.1"), node("Details", path="0.2"), node("Cancel", path="0.3")]
    assert act(nodes) == ("wait", None)


def test_the_last_page_is_done_and_restart_is_not_pressed():
    assert act([node("Not now", path="0.1"), node("Restart now", path="0.2")]) == ("done", None)


@pytest.mark.parametrize("button", ["Try again", "Continue anyway", "Power off"])
def test_failure_and_gate_pages_fail(button):
    nodes = [node("Installation failed", "heading", "0.0"), node(button, path="0.1")]
    assert rune_walk.next_action(nodes, set())[0] == "fail"


def test_keys_for_typed_text():
    assert rune_walk.keys_for("Ab 1-") == ["shift-a", "b", "spc", "1", "minus"]
