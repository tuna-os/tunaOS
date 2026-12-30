"""With Secure Boot off, a gnome-setup install has no TPM unlock to expect (tuna-os/ohio#590)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts/installer-e2e"))

from run_e2e import asks_passphrase_with_tpm, nothing_sealed_verdict  # noqa: E402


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
