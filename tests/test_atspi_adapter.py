"""Tests for scripts/lib/atspi_adapter.py (#4901): control lookup, stall
reasons, absolute-pointer math and the QMP click sequence."""
import json
import os
import socket
import sys
import threading

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts", "lib"))
import atspi_adapter as a  # noqa: E402

TREE = [
    {"role": "push button", "name": "Next", "showing": True, "sensitive": False,
     "x": 800, "y": 600, "w": 100, "h": 40},
    {"role": "push button", "name": "Back", "showing": True, "sensitive": True,
     "x": 10, "y": 600, "w": 100, "h": 40},
    {"role": "push button", "name": "Install", "showing": False, "sensitive": True,
     "x": 0, "y": 0, "w": 1, "h": 1},
]


def test_find_sensitive_control():
    assert a.find_control(TREE, "push button", "back")["x"] == 10


def test_insensitive_stall_is_named():
    with pytest.raises(a.ControlNotFound, match="'Next'.*insensitive"):
        a.find_control(TREE, "push button", "Next")


def test_hidden_stall_is_named():
    with pytest.raises(a.ControlNotFound, match="not showing"):
        a.find_control(TREE, "push button", "Install")


def test_missing_lists_present_names():
    with pytest.raises(a.ControlNotFound, match="Back"):
        a.find_control(TREE, "push button", "Finish")


def test_abs_mapping_and_center():
    assert a.center(TREE[1]) == (60, 620)
    assert a.to_abs(0, 0, 1024, 768) == (0, 0)
    assert a.to_abs(1023, 767, 1024, 768) == (32767, 32767)


def test_click_event_sequence():
    ev = a.click_events(1023, 0, 1024, 768)
    assert ev[0][0]["data"] == {"axis": "x", "value": 32767}
    assert ev[1][0]["data"] == {"down": True, "button": "left"}
    assert ev[2][0]["data"] == {"down": False, "button": "left"}


def test_qmp_click_over_socket(tmp_path):
    path = str(tmp_path / "q.sock")
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(path)
    srv.listen(1)
    got = []

    def serve():
        c, _ = srv.accept()
        f = c.makefile("rwb")
        f.write(b'{"QMP": {}}\n'); f.flush()
        for line in f:
            msg = json.loads(line)
            got.append(msg)
            f.write(b'{"return": {}}\n'); f.flush()
            if len(got) == 4:
                break

    t = threading.Thread(target=serve)
    t.start()
    q = a.Qmp(path)
    a.click_control(q, TREE, "push button", "Back", 1024, 768)
    t.join(5)
    q.close()
    assert [m["execute"] for m in got] == ["qmp_capabilities"] + ["input-send-event"] * 3
