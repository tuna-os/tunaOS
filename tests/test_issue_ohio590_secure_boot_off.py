"""With Secure Boot off, a gnome-setup install has no TPM unlock to expect (tuna-os/ohio#590)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts/installer-e2e"))

import stage_walkers  # noqa: E402
from atspi_match import Page, classify_page  # noqa: E402
from run_e2e import asks_passphrase_with_tpm, nothing_sealed_verdict  # noqa: E402
from stage_walkers import E2E_PASSWORD, enter_disk_passphrase  # noqa: E402


@pytest.mark.parametrize(
    "cell, secure_boot, asks",
    [
        ("bonito:gnome", False, True),
        ("bonito:tuna", False, True),
        ("gurnard:pantheon", False, True),
        ("albacore:gnome-nvidia", False, True),
        ("albacore:gnome", True, False),
        ("tromso:kde", False, False),
        ("bonito:niri", False, False),
    ],
)
def test_which_installs_ask_for_a_passphrase_despite_a_tpm(cell, secure_boot, asks):
    assert asks_passphrase_with_tpm(cell, secure_boot) is asks


@pytest.mark.parametrize("has_token, status", [(False, "pass"), (True, "fail"), (None, "fail")])
def test_only_a_header_without_a_tpm_token_passes(has_token, status):
    record = {"id": "unlock", "status": "pass"}
    nothing_sealed_verdict([record], has_token)
    assert record["status"] == status


def passphrase_page(states=("showing", "sensitive")):
    """The page as run 52853155305 photographed it, its description included."""
    return [
        {"name": "Choose a Disk Passphrase", "role": "label", "path": "0.0", "states": list(states)},
        {
            "name": "The recovery key on the next page unlocks the disk too.",
            "role": "label",
            "path": "0.1",
            "states": list(states),
        },
        {"name": "Passphrase", "role": "password text", "path": "0.2", "states": list(states)},
        {"name": "Confirm Passphrase", "role": "password text", "path": "0.3", "states": list(states)},
        {"name": "Next", "role": "button", "path": "0.4", "states": list(states)},
    ]


def test_the_passphrase_page_is_not_the_recovery_key_page():
    assert classify_page(passphrase_page()) is Page.PASSPHRASE
    # Gone from the screen but still in the tree: the next page wins.
    assert classify_page(passphrase_page(states=("sensitive",))) is Page.RECOVERY_KEY


class PassphraseDriver:
    """Leaves the passphrase page when the forward button is pressed."""

    poll_interval = 0

    def __init__(self):
        self.left = False
        self.last_nodes = []

    def poll(self, app):
        self.last_nodes = [] if self.left else passphrase_page()
        return Page.RECOVERY_KEY if self.left else Page.PASSPHRASE

    def click_primary(self, app, names):
        self.left = True


def test_the_walk_types_the_boot_passphrase_in_both_entries(monkeypatch):
    monkeypatch.setattr(stage_walkers.time, "sleep", lambda _: None)
    typed = []

    def act(app, verb, node, *words):
        typed.append((verb, node["name"], *words))
        return True

    enter_disk_passphrase(PassphraseDriver(), "org.gnome.Setup", act, keys=None)
    assert typed == [
        ("settext", "Passphrase", E2E_PASSWORD),
        ("settext", "Confirm Passphrase", E2E_PASSWORD),
    ]


@pytest.mark.parametrize(
    "screen, keys", [("type to search select a disk", ["esc"]), ("select a disk", [])]
)
def test_escape_only_leaves_the_overview(monkeypatch, screen, keys):
    """The Ohio install could not start under the overview, and Escape goes back a page without it."""
    monkeypatch.setattr(stage_walkers.time, "sleep", lambda _: None)
    pressed = []
    stage_walkers.leave_overview(lambda name: "shot.png", pressed.append, lambda png: screen)
    assert pressed == keys


def test_a_slow_enrolment_is_not_typed_again(monkeypatch):
    """A second press on the passphrase page skips the recovery key page."""
    monkeypatch.setattr(stage_walkers.time, "sleep", lambda _: None)

    class Slow(PassphraseDriver):
        presses = polls = 0

        def click_primary(self, app, names):
            self.presses += 1

        def poll(self, app):
            self.polls += 1
            self.left = self.polls > 4
            return super().poll(app)

    driver, typed = Slow(), []
    enter_disk_passphrase(driver, "org.gnome.Setup", lambda *a: typed.append(a) or True, keys=None)
    assert (driver.presses, len(typed)) == (1, 2)
