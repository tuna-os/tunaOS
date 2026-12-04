"""tunaOS#5390: stage 7 follows `bootc switch` and keeps evidence when it fails.

Image-installer run 47129219542, brussels:xfce: stage 7 ran `bootc switch` in
one SSH call with a 2400 s limit. The call got no answer, and the stage
recorded only "bootc switch failed: no answer". No line of bootc, no guest
journal and no sign of whether the pull moved were kept, and the installed
system has no serial console.

The harness now starts the switch as a unit in the guest, mirrors the guest
journal to the serial port, polls with short SSH calls and records one
sample per poll. When the switch fails or does not end, it records the
bootc journal and the state of the guest.

Falsification: on the unfixed run_e2e.py there is no watched_bootc_switch,
so each test below fails.
"""

import importlib.util
import re
import sys
from pathlib import Path

import pytest

E2E = Path(__file__).resolve().parents[2] / "scripts/installer-e2e"
TARGET = "ghcr.io/tuna-os/brussels@sha256:" + "3f" * 32


def load(name):
    if name in sys.modules:
        return sys.modules[name]
    sys.path.insert(0, str(E2E))
    spec = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


run_e2e = load("run_e2e")
DriverError = load("driver").DriverError


class Guest:
    """A fake root-over-SSH: the switch ends after `ends_after` polls with
    `rc`, or never; `silent_after` polls get no answer."""

    def __init__(self, rc=None, ends_after=3, silent_after=None):
        self.rc, self.ends_after, self.silent_after = rc, ends_after, silent_after
        self.polls, self.calls, self.now = 0, [], 0.0

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def __call__(self, command, timeout=120):
        self.calls.append((command, timeout))
        # No call may wait as long as the switch can take.
        assert timeout <= 180
        if command == run_e2e.SWITCH_SAMPLE:
            self.polls += 1
            if self.silent_after is not None and self.polls > self.silent_after:
                return 1, "no answer"
            done = self.rc is not None and self.polls >= self.ends_after
            rc = str(self.rc) if done else ""
            return 0, f"rc={rc} boot=1234abcd rx_MiB={self.polls * 40} repo_MiB=10 load=1 avail_MiB=900 last=Fetching layer\n"
        if command == run_e2e.SWITCH_DIAGNOSTICS:
            return 0, "--- bootc journal\nbootc[812]: error: Importing: Unexpected EOF in splitstream\n"
        if command.startswith("tail -n 20 "):
            return 0, "error: Switching: Importing: Unexpected EOF in splitstream\n"
        return 0, ""


def switch(guest, **kw):
    return run_e2e.watched_bootc_switch(guest, TARGET, budget=600, poll=60, clock=guest.clock, sleep=guest.sleep, **kw)


def test_the_switch_runs_as_a_unit_and_the_journal_goes_to_the_serial_port():
    guest = Guest(rc=0)
    result = switch(guest)
    start = guest.calls[0][0]
    assert "systemd-run" in start and f"--unit={run_e2e.SWITCH_UNIT}" in start
    assert f"bootc switch {TARGET}" in start
    assert re.search(r"journalctl -f .*> /dev/ttyS0", start)
    # systemd expands "$" in the command of a unit.
    assert "$" not in start.split("systemd-run", 1)[1]
    assert result["rc"] == 0 and "diagnostics" not in result
    assert len(result["samples"]) == 3


def test_a_failed_switch_keeps_its_output_and_the_bootc_journal():
    result = switch(Guest(rc=1, ends_after=2))
    assert result["rc"] == 1
    assert "splitstream" in result["output"]
    assert "bootc journal" in result["diagnostics"]


def test_a_switch_that_does_not_end_keeps_a_sample_per_poll_and_the_guest_state():
    guest = Guest(rc=None, silent_after=4)
    result = switch(guest)
    assert result["rc"] is None
    assert len(result["samples"]) == 10
    assert "rx_MiB=160" in result["samples"][3]
    assert result["samples"][-1].endswith("no answer")
    assert "diagnostics" in result


def test_a_reference_with_a_quote_is_refused():
    with pytest.raises(DriverError):
        run_e2e.watched_bootc_switch(Guest(), "x'; reboot; '", budget=1)


NET_DEV = """Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo:   18323     214    0    0    0     0          0         0    18323     214    0    0    0     0       0          0
enp0s2: 3445919458 2308790    0    0    0     0          0         0  5009978   82935    0    0    0     0       0          0
"""


def test_a_sample_counts_the_bytes_of_an_unpadded_interface(tmp_path):
    # Run 47172222668 read rx_MiB=2 after 3.4 GB came in on enp0s2: the
    # kernel pads only short interface names.
    import subprocess

    net = tmp_path / "dev"
    net.write_text(NET_DEV)
    log = tmp_path / "switch.log"
    log.write_text("\x1b[32m INFO\x1b[0m Starting composefs garbage collection\n")
    command = run_e2e.SWITCH_SAMPLE.replace("/proc/net/dev", str(net)).replace(run_e2e.SWITCH_LOG, str(log))
    out = subprocess.run(["bash", "-c", command], capture_output=True, text=True, check=True).stdout
    assert "rx_MiB=3286 " in out
    assert "\x1b" not in out and "Starting composefs garbage collection" in out
