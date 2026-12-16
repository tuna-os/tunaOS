"""tunaOS#5661: snapper:gnome gets its account from the installer.

What shipped: image-installer run 49701839559. The installed system started
core26-desktop's own first-boot wizard, which the harness does not drive:
stages 5 and 6 failed with a blank screen.

Falsification: behavioural. Drop the fill from walk_to_disk, or let
fill_account_page accept a page with other entries, and these tests fail.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"


def load():
    sys.path.insert(0, str(E2E))
    spec = importlib.util.spec_from_file_location("run_e2e_5661", E2E / "run_e2e.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def node(role, name="", states=("showing", "sensitive")):
    return {"role": role, "name": name, "states": list(states), "path": name}


def account_page():
    return [
        node("label", "Create Your Account"),
        node("text", "a"),
        node("text", "b"),
        node("password text", "c"),
        node("text", "d"),
    ]


def test_the_account_page_takes_name_user_and_both_passwords():
    m = load()
    typed = []
    assert m.fill_account_page(account_page(), lambda v, n, value: typed.append(value) or True)
    assert typed == ["Tester", m.E2E_USER, m.E2E_PASSWORD, m.E2E_PASSWORD]


def test_another_page_is_left_alone():
    m = load()
    search = [node("text", "Search")]
    assert not m.fill_account_page(search, lambda *a: pytest.fail("typed into another page"))


def test_an_account_page_with_missing_entries_fails_loudly():
    m = load()
    with pytest.raises(m.DriverError):
        m.fill_account_page(account_page()[:3], lambda *a: True)


def test_stage_5_waits_for_a_greeter_not_for_any_session():
    m = load()
    assert not m.greeter_on_seat("28 0 root - 28431 user - no -\n29 0 root - 28439 manager-early - no -")
    assert m.greeter_on_seat("c1 120 gdm seat0 900 greeter tty1 no -")


def test_only_snapper_lists_the_account_page():
    stock = (ROOT / "installer-medium/frontends/gnome/pages.conf").read_text()
    assert "installer-account" not in stock
    assert "installer-account;installer;" in (ROOT / "snapper/medium-payload.sh").read_text()
