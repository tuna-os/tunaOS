#!/usr/bin/env python3
"""Guest-side AT-SPI dumper for the installer walkthrough (#4901).

Run inside the live session (as the live user, with DBUS_SESSION_BUS_ADDRESS
set) over SSH:

    atspi-drive-guest.py dump <app-name-substring>

Prints a JSON list of {role, name, text, showing, sensitive, x, y, w, h}. The
host (scripts/lib/atspi_adapter.py) picks a control and clicks it via QMP.
Exits 2 when the app is not on the accessibility bus, 3 when pyatspi is
missing, so the host can report which one.
"""
import json
import sys

MAX_DEPTH = 40


def node_of(acc, state_set, pyatspi):
    try:
        ext = acc.queryComponent().getExtents(pyatspi.DESKTOP_COORDS)
        x, y, w, h = ext.x, ext.y, ext.width, ext.height
    except Exception:
        x = y = w = h = 0
    return {
        "role": acc.getRoleName(),
        "name": acc.name or "",
        "showing": state_set.contains(pyatspi.STATE_SHOWING),
        "sensitive": state_set.contains(pyatspi.STATE_SENSITIVE),
        "x": x, "y": y, "w": w, "h": h,
    }


def walk(acc, out, pyatspi, depth=0):
    if depth > MAX_DEPTH:
        return
    try:
        out.append(node_of(acc, acc.getState(), pyatspi))
        for i in range(acc.childCount):
            walk(acc.getChildAtIndex(i), out, pyatspi, depth + 1)
    except Exception:
        return


def main(argv):
    if len(argv) != 3 or argv[1] != "dump":
        print(__doc__, file=sys.stderr)
        return 64
    try:
        import pyatspi
    except ImportError:
        print("pyatspi is not installed in the guest", file=sys.stderr)
        return 3
    want = argv[2].casefold()
    desktop = pyatspi.Registry.getDesktop(0)
    nodes = []
    for i in range(desktop.childCount):
        app = desktop.getChildAtIndex(i)
        if app is not None and want in (app.name or "").casefold():
            walk(app, nodes, pyatspi)
    if not nodes:
        print(f"no accessible app matching {argv[2]!r}", file=sys.stderr)
        return 2
    json.dump(nodes, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
