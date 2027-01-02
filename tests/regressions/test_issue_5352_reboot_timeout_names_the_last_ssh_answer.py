"""tunaOS#5352: a reboot that times out says what SSH last answered.

wolffish:xfce run 53208474194, CD lane, stage 7: the switched boot showed the
greeter (`cdrom-7-failed.png`) and the serial log ran the desktop contract, but
SSH gave no boot id for 600 s. The record said only "the VM did not come back
after the reboot" and `guest: no answer`, so a hung sshd, a refused connection
and a guest that never booted were indistinguishable.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

E2E = Path(__file__).resolve().parents[2] / "scripts" / "installer-e2e"


def load_run_e2e():
    spec = importlib.util.spec_from_file_location("run_e2e_5352", E2E / "run_e2e.py")
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.path.insert(0, str(E2E))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(E2E))
    return module


def test_timeout_message_carries_the_last_ssh_answer(monkeypatch):
    run_e2e = load_run_e2e()
    clock = iter(range(0, 10_000, 200))
    monkeypatch.setattr(run_e2e.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)

    def root(command, timeout=120):
        if "boot_id" in command and timeout == 30:
            return 1, "no answer"
        return 0, "boot-1\n"

    with pytest.raises(run_e2e.DriverError) as raised:
        run_e2e.reboot_to(root, lambda: None, {}, "sha256:x")
    message = str(raised.value)
    assert "did not come back after the reboot" in message
    assert "no answer" in message
