"""tunaOS#5780: a USB lane's switch reboot must boot its installed target disk.

The tromso:kde USB lane passed install and desktop status but did not return
after the switch reboot (run 49576158474); CD-ROM passed with the same image
digests. Each lane keeps its own OVMF variable store, and the installed-only
QEMU command did not explicitly prioritize the target disk on a later reboot.

Falsification: this structural test fails while the disk-only QEMU command
does not give the target disk the first boot index. The evidence tests fail
while the stage 7 reboot has no reboot_and_wait that records a timeout.
"""

import itertools
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"
sys.path.insert(0, str(E2E))

import run_e2e


def test_disk_only_vm_prioritizes_the_installed_target_on_reboot(tmp_path):
    command = run_e2e.build_qemu_cmd(
        "medium.iso",
        "target.qcow2",
        tmp_path,
        2222,
        "disk",
        "/usr/share/OVMF/OVMF_CODE.fd",
    )

    target = command.index("file=target.qcow2,format=qcow2,if=none,id=target")
    disk = next(i for i, arg in enumerate(command) if arg.startswith("virtio-blk-pci,drive=target,"))
    assert target < disk
    assert command[disk] == "virtio-blk-pci,drive=target,serial=TARGET,bootindex=0"


# The boot-order fix above did not end the failure (run 50878293721), and the
# record of a stage 7 reboot timeout held nothing to name the cause with. The
# tests below hold the evidence that such a timeout must leave.
WANT = "sha256:b3b98258aaaabbbbcccc"


class Guest:
    """A guest on a fake clock; `answer` gives each poll after the reboot."""

    def __init__(self, answer):
        self.now = 0.0
        self.answer = answer
        self.commands = []
        self.shots = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def shot(self, name):
        self.shots.append((self.now, name))

    def root(self, command, timeout=120):
        self.commands.append(command)
        if command == run_e2e.BOOT_ID:
            rebooted = "systemctl reboot" in self.commands
            return self.answer(self.now) if rebooted else (0, "old-boot\n")
        return 0, ""


class FakeQmp:
    def __init__(self, status="running", error=None):
        self.status, self.error = status, error

    def run(self, *commands):
        assert commands == ({"execute": "query-status"},)
        if self.error:
            raise self.error
        return [{"return": {"status": self.status, "running": self.status == "running"}}]


def reboot(guest, record, tmp_path, qmp=None):
    run_e2e.reboot_and_wait(
        guest.root, WANT, record, guest.shot, lambda: None, qmp or FakeQmp(),
        tmp_path / "serial-usb-installed.log", clock=guest.clock, sleep=guest.sleep,
    )


def test_a_reboot_timeout_records_the_polls_the_vm_state_and_the_serial_tail(tmp_path):
    (tmp_path / "serial-usb-installed.log").write_text("early\nsystemd-shutdown[1]: Rebooting.\n")
    guest, record = Guest(lambda now: (0, "old-boot\n")), {}
    with pytest.raises(run_e2e.DriverError) as failure:
        reboot(guest, record, tmp_path, FakeQmp("guest-panicked"))

    error = str(failure.value)
    assert error.startswith("the VM did not come back after the reboot\n")
    assert "serial-usb-installed.log" in error
    assert error.endswith("systemd-shutdown[1]: Rebooting.")
    assert record["boot-id-before-reboot"] == "old-boot"
    assert record["qmp-status"]["status"] == "guest-panicked"
    assert record["reboot-polls"][0] == "want=b3b98258aaaa t=10s rc=0 boot_id=old-boot"
    assert len(record["reboot-polls"]) == 60


def test_the_reboot_wait_takes_one_screenshot_a_minute(tmp_path):
    guest = Guest(lambda now: (255, ""))
    with pytest.raises(run_e2e.DriverError):
        reboot(guest, {}, tmp_path)

    names = [name for _, name in guest.shots]
    assert names == [f"7-reboot-b3b98258aaaa-{n:02d}" for n in range(1, 11)]
    times = [at for at, _ in guest.shots]
    assert {b - a for a, b in itertools.pairwise(times)} == {60}


def test_the_recorded_polls_are_capped_over_both_reboots(tmp_path):
    record = {"reboot-polls": [f"poll {n}" for n in range(60)]}
    reboot(Guest(lambda now: (0, "new-boot\n") if now >= 30 else (255, "")), record, tmp_path)

    assert len(record["reboot-polls"]) == 60
    assert record["reboot-polls"][0] == "poll 3"
    assert record["reboot-polls"][-1] == "want=b3b98258aaaa t=30s rc=0 boot_id=new-boot"
    # A guest that came back leaves no failure evidence.
    assert "qmp-status" not in record


def test_a_dead_monitor_is_recorded_and_does_not_replace_the_timeout(tmp_path):
    record = {}
    with pytest.raises(run_e2e.DriverError, match="did not come back"):
        reboot(
            Guest(lambda now: (1, "no answer")), record, tmp_path,
            FakeQmp(error=run_e2e.DriverError("QMP connect failed: refused")),
        )
    assert record["qmp-status"] == "QMP connect failed: refused"


def test_a_silent_monitor_is_a_driver_error(tmp_path, monkeypatch):
    """An OSError here left stage 7 uncaught, and run_boot then wrote the lane as a failed live boot."""
    monkeypatch.setattr(run_e2e.Qmp, "TIMEOUT", 0.1)
    path = tmp_path / "qmp.sock"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(path))
        server.listen(1)
        with pytest.raises(run_e2e.DriverError):
            run_e2e.Qmp(path).run({"execute": "query-status"})


def test_the_serial_journal_runs_before_each_reboot_and_outlives_the_shutdown(tmp_path):
    guest = Guest(lambda now: (0, "new-boot\n"))
    reboot(guest, {}, tmp_path)

    assert guest.commands.index(run_e2e.SERIAL_JOURNAL) < guest.commands.index("systemctl reboot")
    # A unit with default dependencies conflicts with shutdown.target, so
    # systemd stops it before the shutdown messages that it must forward.
    assert "DefaultDependencies=no" in run_e2e.SERIAL_JOURNAL
