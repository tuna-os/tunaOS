"""tunaOS#5593: the stage record keeps the kernel's disk lines and a journal
that PID1's varlink debug did not fill.

snapper:gnome failed at the partition step (runs 47576303362, 48206376855):
systemd-repart exited 1 after "Informing kernel about changed partitions...",
and lsblk then showed the target with no partitions. The record had no
kernel line about the disk (the dmesg greps were for hung tasks, OOM and AVC
only), and with live_kargs=systemd.log_level=debug the 40-line journal
section held only "systemd[1]: varlink-..." lines.

Falsification: behavioural. Each test runs the section's own shell command
against stub sudo, dmesg and journalctl. On the unfixed run_e2e.py there is
no "kernel" section, and the journal section's tail is all varlink lines.
"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

E2E = Path(__file__).resolve().parents[2] / "scripts/installer-e2e"


def load():
    sys.path.insert(0, str(E2E))
    spec = importlib.util.spec_from_file_location("run_e2e_5593", E2E / "run_e2e.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


run_e2e = load()


def section(name):
    return {n: cmd for n, cmd, _ in run_e2e.DAEMON_SECTIONS}[name]


def run_with_stubs(tmp_path, cmd, stubs):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    (bindir / "sudo").write_text('#!/bin/sh\nexec "$@"\n')
    (bindir / "sudo").chmod(0o755)
    for name, text in stubs.items():
        data = tmp_path / f"{name}.out"
        data.write_text(text)
        (bindir / name).write_text(f"#!/bin/sh\ncat '{data}'\n")
        (bindir / name).chmod(0o755)
    done = subprocess.run(
        ["sh", "-c", cmd],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"},
    )
    return done.stdout


def test_the_kernel_section_keeps_the_disk_lines(tmp_path):
    disk = [
        "[  690.1] blk_update_request: I/O error, dev vda, sector 2048 op 0x1:(WRITE)",
        "[  690.2] device-mapper: ioctl: error adding target to table",
        "[  690.3] loop0: detected capacity change from 0 to 6291456",
        "[  690.4] EXT4-fs (dm-0): mounted filesystem",
    ]
    noise = [f"[  {n}.0] usb 1-1: new high-speed USB device" for n in range(300)]
    out = run_with_stubs(
        tmp_path, section("kernel"), {"dmesg": "\n".join(disk[:2] + noise + disk[2:]) + "\n"}
    )
    for line in disk:
        assert line in out
    assert "usb 1-1" not in out
    # Bounded: a flood of disk lines keeps the newest.
    flood = [f"[ {n}.0] vda: write error {n}" for n in range(500)]
    out = run_with_stubs(tmp_path, section("kernel"), {"dmesg": "\n".join(flood) + "\n"})
    assert "write error 499" in out and "write error 100\n" not in out
    assert len(out.splitlines()) <= 40


def test_the_journal_section_drops_pid1_varlink_debug(tmp_path):
    reason = '[  684.8] localhost fishermand[812]: level=WARN msg="systemd-repart stderr" line="Failed to reread"'
    varlink = [
        f"[  684.7] localhost systemd[1]: varlink-67-67: Changing state idle-server → pending-disconnect {n}"
        for n in range(400)
    ]
    # Run 48214067693: each sudo of the capture itself logs a PAM session and
    # its audit records.
    harness = []
    for n in range(100):
        harness += [
            f"[  572.5] localhost audit[{60000 + n}]: AUDIT1105 pid={60000 + n} uid=1000 msg='op=PAM:session_open'",
            f"[  572.5] localhost sudo[{60000 + n}]: pam_unix(sudo:session): session opened for user root(uid=0)",
            f"[  572.5] localhost sudo[{60000 + n}]: liveuser :  PWD=/home/liveuser ; USER=root ; COMMAND=/usr/bin/true",
        ]
    journal = (
        "\n".join(
            [reason]
            + varlink
            + ["[  685.0] localhost systemd[1]: Started session-3.scope."]
            + harness
        )
        + "\n"
    )
    out = run_with_stubs(tmp_path, section("journal"), {"journalctl": journal})
    assert reason in out
    assert "Started session-3.scope" in out
    assert "varlink-67-67" not in out
    assert "AUDIT1105" not in out and "pam_unix(sudo" not in out and "COMMAND=" not in out


def test_the_kernel_section_is_kept_and_fishermand_stays_last():
    names = [n for n, _, _ in run_e2e.DAEMON_SECTIONS]
    assert "kernel" in names
    assert names[-1] == "fishermand"
    out = "".join(f"{run_e2e.SECTION_MARK}{n}\nline of {n}\n" for n in names)
    state = run_e2e.cap_sections(out)
    assert "--- kernel\nline of kernel" in state
