"""tunaOS#5661: the installer walk fills the Snapper user page entries.

pages-snapper.conf adds the user page to the gnome-setup flow. walk_to_disk
used to click Next on every page without filling anything; on the user page
Next stays off until the account entries hold values, so the walk never
reached the disk page. With act given, the walk types the e2e account into
empty sensitive entries first. Pages without entries (every GNOME cell
without the user page) walk as before.

Falsification: behavioral. Revert walk_to_disk to click-only and
test_the_walk_fills_empty_entries_before_clicking fails (act never called);
fill entries that already hold text and test_entries_with_text_are_left_alone
fails.
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"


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


def node(name, role, path, text=""):
    return {
        "name": name, "role": role, "states": ["showing", "sensitive"],
        "path": path, "ext": [10, 10, 80, 30], "text": text,
    }


def test_the_walk_fills_empty_entries_before_clicking():
    run_e2e = load("run_e2e")
    driver_mod = load("driver")
    user_page = [
        node("Full Name", "text", "0"),
        node("Username", "text", "1"),
        node("Password", "password text", "2"),
        node("Next", "button", "3"),
        node("Create Account", "label", "4"),
    ]
    disk_page = [node("Install Location", "label", "0")]
    pages = [user_page, disk_page]
    state = {"at": 0}
    sets = []

    def dump(_app):
        return pages[min(state["at"], len(pages) - 1)]

    def click(*commands):
        state["at"] += 1

    def act(_app, verb, target, *words):
        sets.append((verb, target["name"], words))
        target["text"] = words[0]
        return True

    drv = driver_mod.Driver(dump, click, poll_interval=0)
    assert run_e2e.walk_to_disk(drv, "setup", lambda _n: None, timeout=30, act=act) == 1
    assert ("settext", "Full Name", ("Tester",)) in sets
    assert ("settext", "Username", (run_e2e.E2E_USER,)) in sets
    assert ("settext", "Password", (run_e2e.E2E_PASSWORD,)) in sets


def test_entries_with_text_are_left_alone():
    run_e2e = load("run_e2e")
    driver_mod = load("driver")
    user_page = [
        node("Username", "text", "0", text="tester"),
        node("Next", "button", "1"),
    ]
    disk_page = [node("Install Location", "label", "0")]
    pages = [user_page, disk_page]
    state = {"at": 0}
    sets = []

    def dump(_app):
        return pages[min(state["at"], len(pages) - 1)]

    def click(*commands):
        state["at"] += 1

    def act(_app, verb, target, *words):
        sets.append((verb, target["name"], words))
        return True

    drv = driver_mod.Driver(dump, click, poll_interval=0)
    assert run_e2e.walk_to_disk(drv, "setup", lambda _n: None, timeout=30, act=act) == 1
    assert sets == []
