"""tunaOS#5661: installer-pages passed although no account was ever typed.

gnome-setup skipped the Snapper user page, walk_to_disk returned on the disk
page, and the stage said "pass" (image-installer run 51308820651). The failure
showed only stages later, as a login that did not work. On a `snapper:` cell
the disk page is now an error until the walk typed the username and the
password. Other cells make the account later and keep their behaviour.

Falsification: behavioural. Drop the need_account check from walk_to_disk, or
the argument from middle_stages_atspi, and the tests of the snapper cell fail.
"""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

E2E = Path(__file__).resolve().parents[2] / "scripts/installer-e2e"


def load(name):
    if str(E2E) not in sys.path:
        sys.path.insert(0, str(E2E))
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def node(name, role, path):
    return {
        "name": name, "role": role, "states": ["showing", "sensitive"],
        "path": path, "ext": [10, 10, 80, 30], "text": "",
    }  # fmt: skip


WELCOME = [node("Language", "label", "0"), node("Next", "button", "1")]
DISK = [node("Install Location", "label", "0")]


def user_page():
    return [
        node("Full Name", "text", "0"),
        node("Username", "text", "1"),
        node("Password", "password text", "2"),
        node("Confirm Password", "password text", "3"),
        node("Next", "button", "4"),
    ]


def walk(run_e2e, monkeypatch, pages, works=True, **kwargs):
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    at, typed = [0], []

    def act(_app, verb, target, *words):
        assert verb == "settext"
        typed.append((target["name"], *words))
        if works:
            target["text"] = words[0]
        return works

    def click(*_commands):
        at[0] += 1

    driver = load("driver").Driver(lambda _app: pages[min(at[0], len(pages) - 1)], click, poll_interval=0)
    run_e2e.walk_to_disk(driver, "setup", lambda _n: None, timeout=30, act=act, **kwargs)
    return typed


def test_the_disk_page_without_a_user_page_is_an_error(monkeypatch):
    run_e2e = load("run_e2e")
    with pytest.raises(run_e2e.DriverError, match="username.*password"):
        walk(run_e2e, monkeypatch, [WELCOME, DISK], need_account=True)


def test_values_that_did_not_reach_the_entries_do_not_count(monkeypatch):
    run_e2e = load("run_e2e")
    with pytest.raises(run_e2e.DriverError, match="username.*password"):
        walk(run_e2e, monkeypatch, [user_page(), DISK], works=False, need_account=True)


def test_the_walk_types_both_password_rows(monkeypatch):
    run_e2e = load("run_e2e")
    typed = walk(run_e2e, monkeypatch, [WELCOME, user_page(), DISK], need_account=True)
    assert ("Username", run_e2e.E2E_USER) in typed
    assert ("Password", run_e2e.E2E_PASSWORD) in typed
    assert ("Confirm Password", run_e2e.E2E_PASSWORD) in typed


@pytest.mark.parametrize(("cell", "status"), [("snapper:gnome", "fail"), ("bonito:gnome", "pass")])
def test_the_stage_fails_on_a_snapper_cell_only(monkeypatch, cell, status):
    run_e2e = load("run_e2e")
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    pages, at = [WELCOME, [*DISK, node("QEMU HARDDISK", "list item", "1")]], [0]

    class Guest:
        misses = 0

        def __init__(self, _args):
            pass

        def dump(self, _app):
            return pages[min(at[0], 1)]

        def press(self, *_a):
            at[0] += 1
            return True

        def act(self, *_a):
            return True

    def stop(*_a, **_k):
        raise run_e2e.DriverError("stop after the pages")

    monkeypatch.setattr(run_e2e, "GuestAtspi", Guest)
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, ""))
    monkeypatch.setattr(run_e2e, "daemon_state", lambda _args: "")
    monkeypatch.setattr(load("atspi_match"), "lists_target", lambda _n: True)
    monkeypatch.setattr(run_e2e, "walk_install", stop)
    args = SimpleNamespace(cell=cell, ssh_port=0, ssh_key="", filesystem="xfs")
    results = []
    qmp = SimpleNamespace(run=stop, send_keys=None)
    run_e2e.middle_stages_atspi(args, lambda _n: None, qmp, results, "org.gnome.Setup")
    stage = next(r for r in results if r["id"] == "installer-pages")
    assert stage["status"] == status, stage
    if status == "fail":
        assert "no username" in stage["error"]
