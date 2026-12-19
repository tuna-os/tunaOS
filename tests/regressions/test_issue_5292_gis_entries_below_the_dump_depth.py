"""tunaOS#5292: the AT-SPI dump must reach the About You entries of gnome-initial-setup 51.

bonito-rawhide:tuna run 46703632252 stopped stage 5 on the About You page:
"no button: [... 'Full Name Full Name', 'Username Username' ...] entries=[]".
gnome-initial-setup 51 puts the entries in AdwEntryRows. Measured in a
fedora:45 container (gnome-initial-setup 51.1, gtk4 4.24.2, libadwaita
1.10.0), the rows are at depth 29 and the `text` entries at depth 32.
`atspi_dump_guest.walk` stopped at depth 30, so the dump had the rows and
not the entries, and the driver had nothing to type into.

The test builds that measured chain of roles, runs the real `walk`, and runs
the entry filter of `drive_initial_setup` on the result.

Falsification: behavioural. With the old `depth > 30` limit, `walk` gives
no `text` node and both assertions fail.
"""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"

# Root to the Full Name entry, as AT-SPI reported it on the About You page
# of gnome-initial-setup 51.1 (fedora:45).
GIS51_CHAIN = [
    ("application", "gnome-initial-setup"),
    ("frame", "Initial Setup"),
    ("scroll pane", ""),
    ("panel", ""),
    ("panel", ""),
    ("grouping", ""),
    ("panel", ""),
    ("grouping", ""),
    ("grouping", ""),
    ("scroll pane", ""),
    ("panel", ""),
    ("grouping", ""),
    ("panel", ""),
    ("grouping", ""),
    ("panel", ""),
    ("panel", ""),
    ("grouping", ""),
    ("panel", ""),
    ("grouping", ""),
    ("panel", ""),
    ("grouping", ""),
    ("scroll pane", ""),
    ("panel", ""),
    ("grouping", ""),
    ("panel", ""),
    ("grouping", ""),
    ("panel", ""),
    ("panel", ""),
    ("list", ""),
]
ROW_TAIL = [("panel", ""), ("panel", "")]


def load(name):
    """Load a scripts/installer-e2e module; run_e2e imports its siblings by name."""
    if str(E2E) not in sys.path:
        sys.path.insert(0, str(E2E))
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class StateSet:
    def __init__(self, states):
        self.states = states

    def contains(self, state):
        return state in self.states


class FakeAtspi:
    class StateType:
        SHOWING = "showing"
        VISIBLE = "visible"
        SENSITIVE = "sensitive"
        FOCUSABLE = "focusable"
        FOCUSED = "focused"
        CHECKED = "checked"
        EDITABLE = "editable"
        SELECTED = "selected"
        ENABLED = "enabled"
        ACTIVE = "active"


class Node:
    def __init__(self, role, name, children=(), states=("showing", "visible", "sensitive")):
        self.role, self.name, self.children, self.states = role, name, list(children), states

    def get_role_name(self):
        return self.role

    def get_name(self):
        return self.name

    def get_child_count(self):
        return len(self.children)

    def get_child_at_index(self, i):
        return self.children[i]

    def get_state_set(self):
        return StateSet(self.states)

    def get_extents(self, _coords):
        raise RuntimeError("no extents in this fake")

    def get_text_iface(self):
        return None

    def get_description(self):
        return ""


def entry_row(title):
    """An AdwEntryRow: the row, two panels, then the title labels and the entry."""
    editable = ("showing", "visible", "sensitive", "focusable", "editable")
    leaf = [Node("label", title), Node("label", title), Node("text", title, states=editable)]
    node = Node(*ROW_TAIL[-1], children=leaf)
    node = Node(*ROW_TAIL[0], children=[node])
    return Node("list item", f"{title} {title}", children=[node])


def gis51_tree():
    node = Node(*GIS51_CHAIN[-1], children=[entry_row("Full Name"), entry_row("Username")])
    for role, name in reversed(GIS51_CHAIN[:-1]):
        node = Node(role, name, children=[node])
    return node


def test_the_dump_holds_the_entries_of_the_about_you_page():
    guest = load("atspi_dump_guest")
    out = []
    guest.walk(gis51_tree(), out, FakeAtspi)
    texts = {n["name"]: n["path"].count(".") for n in out if n["role"] == "text"}
    assert texts == {"Full Name": 32, "Username": 32}, texts


def test_the_first_boot_driver_finds_values_for_them():
    guest = load("atspi_dump_guest")
    load("atspi_match")
    run_e2e = load("run_e2e")
    out = []
    guest.walk(gis51_tree(), out, FakeAtspi)
    entries = [n for n in out if n["role"] in run_e2e.ENTRY_ROLES and "sensitive" in n["states"]]
    values = {n["name"]: run_e2e.setup_entry_value(n, "") for n in entries}
    assert values == {"Full Name": "Tester", "Username": run_e2e.E2E_USER}, values
