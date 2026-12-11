"""Host-side AT-SPI adapter for the installer walkthrough (#4901).

The guest runs ``scripts/atspi-drive-guest.py dump <app>`` inside the live
session and prints the accessibility tree as JSON (one node per widget, with
screen extents). This module picks a control out of that tree and clicks it
with QMP ``input-send-event`` on a USB tablet (absolute pointer), because a
Wayland guest accepts no synthetic input from inside the session.

Pure functions plus a tiny QMP client, so the logic is unit-testable without
QEMU. OCR stays the check that a screen renders; this answers *which control*
is missing or insensitive when a screen does not advance.
"""
import json
import socket

ABS_MAX = 32767


class ControlNotFound(Exception):
    """Raised when a wanted control is absent, hidden or insensitive.

    ``str(e)`` names the control and the reason, so a stall reads
    "'Next' (push button) is present but insensitive" instead of
    "screen did not advance".
    """


def parse_dump(text):
    nodes = json.loads(text)
    if not isinstance(nodes, list):
        raise ValueError("atspi dump is not a JSON list")
    return nodes


def find_control(nodes, role, name):
    """Return the showing+sensitive node matching role/name (case-insensitive).

    Raises ControlNotFound with the precise reason otherwise.
    """
    want = name.casefold()
    matches = [n for n in nodes
               if n.get("role") == role
               and (n.get("name") or "").casefold() == want]
    if not matches:
        seen = sorted({n.get("name") for n in nodes
                       if n.get("role") == role and n.get("name")})
        raise ControlNotFound(
            f"'{name}' ({role}) not in the accessibility tree; "
            f"{role} names present: {seen}")
    for n in matches:
        if n.get("showing") and n.get("sensitive"):
            return n
    n = matches[0]
    why = []
    if not n.get("showing"):
        why.append("not showing")
    if not n.get("sensitive"):
        why.append("insensitive")
    raise ControlNotFound(f"'{name}' ({role}) is present but {' and '.join(why)}")


def center(node):
    return node["x"] + node["w"] // 2, node["y"] + node["h"] // 2


def to_abs(x, y, width, height):
    """Map screen pixels to the 0..32767 absolute-axis range."""
    return (round(x * ABS_MAX / max(width - 1, 1)),
            round(y * ABS_MAX / max(height - 1, 1)))


def click_events(x, y, width, height):
    """QMP ``input-send-event`` argument lists: move, press, release."""
    ax, ay = to_abs(x, y, width, height)
    return [
        [{"type": "abs", "data": {"axis": "x", "value": ax}},
         {"type": "abs", "data": {"axis": "y", "value": ay}}],
        [{"type": "btn", "data": {"down": True, "button": "left"}}],
        [{"type": "btn", "data": {"down": False, "button": "left"}}],
    ]


class Qmp:
    """Minimal QMP client over a unix socket."""

    def __init__(self, path, timeout=5):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.sock.connect(path)
        self.buf = b""
        self._read_msg()  # greeting
        self.execute("qmp_capabilities")

    def _read_msg(self):
        while b"\n" not in self.buf:
            d = self.sock.recv(65536)
            if not d:
                raise ConnectionError("QMP socket closed")
            self.buf += d
        line, self.buf = self.buf.split(b"\n", 1)
        return json.loads(line)

    def execute(self, cmd, arguments=None):
        msg = {"execute": cmd}
        if arguments is not None:
            msg["arguments"] = arguments
        self.sock.sendall(json.dumps(msg).encode() + b"\n")
        while True:
            r = self._read_msg()
            if "event" in r:
                continue
            if "error" in r:
                raise RuntimeError(f"QMP {cmd}: {r['error']}")
            return r.get("return")

    def close(self):
        self.sock.close()


def click_at(qmp, x, y, width, height):
    for events in click_events(x, y, width, height):
        qmp.execute("input-send-event", {"events": events})


def click_control(qmp, nodes, role, name, width, height):
    """Find role/name in *nodes* and click it. Raises ControlNotFound."""
    node = find_control(nodes, role, name)
    x, y = center(node)
    click_at(qmp, x, y, width, height)
    return node
