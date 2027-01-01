"""The decisions of the Rune installer walker (tunaOS#6612).

Node lists stand for AT-SPI dumps of the pages of tuna-os/installer's
shared/wizard: the walker must fill the account, choose the 64 GiB target and
not the other disks, and never press past a question that is still counting.
"""

import os
import subprocess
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


class LocalGuest:
    """A guest whose shell is a local one, with `sudo` that only runs its words."""

    def __init__(self, tmp_path):
        stubs = tmp_path / "stubs"
        stubs.mkdir()
        (stubs / "sudo").write_text('#!/bin/sh\n[ "$1" = -n ] && shift\nexec "$@"\n')
        (stubs / "sudo").chmod(0o755)
        self.env = {"HOME": str(tmp_path / "home"), "PATH": f"{stubs}:{os.environ['PATH']}"}

    def run(self, command, stdin=None, check=False):
        return subprocess.run(
            ["sh", "-c", command], input=stdin, capture_output=True, text=True, env=self.env, check=check
        )


@pytest.mark.parametrize("receipt, marker_stays", [(None, False), ("", False), ('{"schemaVersion":1}', True)])
def test_the_live_marker_is_dropped_only_without_a_media_receipt(tmp_path, receipt, marker_stays):
    etc = tmp_path / "bootc-installer"
    etc.mkdir()
    (etc / "live-iso-mode").touch()
    if receipt is not None:
        (etc / "media-input.json").write_text(receipt)
    rune_walk.drop_bare_live_marker(LocalGuest(tmp_path), etc=str(etc))
    assert (etc / "live-iso-mode").exists() is marker_stays


def test_the_frontends_install_log_is_collected_when_other_files_are_missing(tmp_path):
    state = tmp_path / "home/.var/app" / rune_walk.APP_ID / ".local/state/tuna-installer"
    state.mkdir(parents=True)
    (state / "install.log").write_text("error: fisherman says why\n")
    out = tmp_path / "out"
    out.mkdir()
    rune_walk.collect_logs(LocalGuest(tmp_path), out, failed=False)
    assert "fisherman says why" in (out / "rune-installer.log").read_text()


def test_one_log_that_cannot_be_read_does_not_lose_the_others(tmp_path):
    class Hangs(LocalGuest):
        def run(self, command, stdin=None, check=False):
            if "podman" in command:
                raise subprocess.TimeoutExpired(command, 120)
            return super().run(command, stdin, check)

    out = tmp_path / "out"
    out.mkdir()
    rune_walk.collect_logs(Hangs(tmp_path), out, failed=True)
    assert "TimeoutExpired" in (out / "guest-podman-images.log").read_text()
    assert {f"{name}.log" for name in rune_walk.FAILURE_LOGS} <= {p.name for p in out.iterdir()}
