"""tunaOS#6008: nothing booted the release image, so its first boot was unproven.

The gate image has an autologin account and never shows the setup wizard.
`ci.sh firstboot` installs the release image, drives the wizard with QMP keys
and looks for the account on the disk. These tests hold that the workflow runs
it on the release image and that the stage puts no account there.

Falsification: behavioural for the stage, the probe and the disk check, which
run here with the VM and the disk stubbed; structural for the workflow step
(remove it from build-snapper.yml and
test_the_gate_job_checks_the_release_image fails).
"""

import base64
import json
import os
import re
import socket
import subprocess
import threading
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / "snapper/ci.sh").read_text()


def function(name):
    return re.search(rf"^{name}\(\) \{{\n.*?^\}}$", CI, re.MULTILINE | re.DOTALL).group(0)


def test_the_gate_job_checks_the_release_image():
    jobs = yaml.safe_load((ROOT / ".github/workflows/build-snapper.yml").read_text())["jobs"]
    steps = jobs["gate"]["steps"]
    runs = [s.get("run", "") for s in steps]
    (at,) = [i for i, run in enumerate(runs) if run.strip() == "snapper/ci.sh firstboot"]
    step = steps[at]
    assert step["env"]["VARIANT"] == "release"
    assert step["continue-on-error"] is True and step["timeout-minutes"]
    assert at > next(
        i for i, s in enumerate(steps) if s.get("name", "").startswith("Build the release image")
    )


def test_the_stage_adds_no_account_to_the_image():
    body = function("firstboot")
    assert '[ "$VARIANT" = release ]' in body and "install_disk" in body
    for forbidden in ("useradd", "--user ", "ssh", "podman build", "chpasswd"):
        assert forbidden not in body


def test_the_keys_reach_qemu(tmp_path):
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(tmp_path / "qmp.sock"))
    server.listen()
    sent = []

    def serve():
        conn = server.accept()[0]
        stream = conn.makefile("rw")
        stream.write("{}\n")
        stream.flush()
        for line in stream:
            sent.append(json.loads(line))
            stream.write('{"return": {}}\n')
            stream.flush()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    script = f"set -eu\nW={tmp_path}\n{function('sendkeys')}\nsendkeys text:a1- shift+tab ret"
    subprocess.run(["bash", "-c", script], check=True, timeout=30)
    thread.join(10)
    keys = [[k["data"] for k in c["arguments"]["keys"]] for c in sent if c["execute"] == "send-key"]
    assert keys == [["a"], ["1"], ["minus"], ["shift", "tab"], ["ret"]]


def run_stage(tmp_path, desktop, account, serial=""):
    """The real stage, with the VM, the disk and the sleeps replaced.

    `account` is the status of disk_has_account; `serial` is what the guest
    writes to the console.
    """
    (tmp_path / "guest.txt").write_text(serial)
    stubs = f"""set -euo pipefail
W={tmp_path} EV={tmp_path}/evidence HERE={ROOT}/snapper VARIANT=release DESKTOP={desktop} BOOT_MINUTES=1
log() {{ :; }}
sleep() {{ wait; SECONDS=$((SECONDS + $1)); }}
shot() {{ :; }}
sendkeys() {{ echo "keys $*"; }}
python3() {{ :; }}
install_disk() {{ echo "installed $DISK"; }}
qemu_setup() {{ QEMU_CMD=qemu-system-x86_64 QEMU_ARGS=(); }}
disk_has_account() {{ return {account}; }}
qemu-system-x86_64() {{ cp "$W/guest.txt" "$EV/serial.log"; }}
kill() {{ :; }}
"""
    names = ("probe_credentials", "frame", "firstboot")
    script = stubs + "\n".join(function(n) for n in names) + "\nfirstboot"
    return subprocess.run(
        ["bash", "-c", script], check=False, capture_output=True, text=True, timeout=60
    )


def test_the_stage_runs_to_the_account_check(tmp_path):
    done = run_stage(tmp_path, "gnome", account=0)
    assert done.returncode == 0, done.stderr
    assert "disk-firstboot.raw" in done.stdout
    frames = (tmp_path / "evidence/firstboot/frames.log").read_text()
    assert "001-" in frames and "account-before" in frames and "top-bar" in frames


def test_a_wizard_without_an_account_fails(tmp_path):
    done = run_stage(tmp_path, "gnome", account=1)
    assert done.returncode != 0 and "no snaptest account" in done.stderr


def test_an_unreadable_disk_is_not_a_wizard_failure(tmp_path):
    done = run_stage(tmp_path, "gnome", account=2)
    assert done.returncode != 0
    assert "cannot read the test disk" in done.stderr and "no snaptest account" not in done.stderr


def test_the_disk_check_says_when_it_cannot_read_the_disk(tmp_path):
    for stubs in (
        "sudo() { return 1; }",  # losetup fails
        'sudo() { [ "$2" != --find ] || echo /dev/loop-none; [ "$1" != blkid ]; }',  # no ext4
    ):
        script = (
            f"set -eu\nW={tmp_path} EV={tmp_path} DISK=x\n{stubs}\n{function('disk_has_account')}\n"
        )
        script += "rc=0; disk_has_account snaptest || rc=$?; echo $rc"
        done = subprocess.run(
            ["bash", "-c", script], check=False, capture_output=True, text=True, timeout=30
        )
        assert done.stdout.strip() == "2", done.stderr


def probe_files():
    script = f'{function("probe_credentials")}\nprobe_credentials\nprintf "%s\\n" "${{smbios[@]}}"'
    done = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, check=True, timeout=30
    )
    found = re.findall(r"credential\.binary:(\S+?)=(\S+)", done.stdout)
    return {name: base64.b64decode(value).decode() for name, value in found}


def sample(tmp_path, processes):
    """One run of the guest probe; `processes` maps a comm to its command line."""
    listing = "\n".join(f"root {args}" for args in processes.values())
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (tmp_path / "comms").write_text("".join(f"{comm}\n" for comm in processes))
    (tmp_path / "ps.txt").write_text(listing + "\n")
    stubs = {
        "pgrep": f'grep -qx "$2" {tmp_path}/comms',
        "ps": f"cat {tmp_path}/ps.txt",
        "systemctl": "echo active",
        "loginctl": "echo '2 1000 snaptest seat0'",
        "snap": "true",
    }
    for name, body in stubs.items():
        (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / name).chmod(0o755)
    console = tmp_path / "console"
    probe = probe_files()["snapper.probe"].replace("/dev/ttyS0", str(console))
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    subprocess.run(["sh", "-c", probe], check=True, env=env, timeout=30)
    return console.read_text()


def test_only_the_wizard_process_counts_as_the_wizard(tmp_path):
    seeding = {
        "snap-seccomp": "/usr/lib/snapd/snap-seccomp compile /x/snap.ubuntu-desktop-init.ubuntu-desktop-init.src",
        "mount": "mount -t squashfs /var/lib/snapd/snaps/ubuntu-desktop-init_x1.snap /snap/x",
        "snap": "snap run --hook=configure ubuntu-desktop-init",
    }
    serial = sample(tmp_path, seeding)
    done = run_stage(tmp_path, "gnome", account=0, serial=serial)
    assert "wizard process seen" not in done.stdout

    serial = sample(
        tmp_path, {**seeding, "ubuntu_init": "/snap/ubuntu-desktop-init/x1/bin/ubuntu_init"}
    )
    done = run_stage(tmp_path, "gnome", account=0, serial=serial)
    assert "wizard process seen" in done.stdout


def test_the_probe_takes_one_sample_a_process():
    files = probe_files()
    probe, unit = files["snapper.probe"], files["systemd.extra-unit.snapper-probe.service"]
    assert not re.search(r"\b(while|until|for)\b.*\bdo\b", probe, re.DOTALL)
    for line in ("Restart=always", "RestartSec=20", "StartLimitIntervalSec=0"):
        assert line in unit.splitlines()


def test_login_keys_are_sent_only_without_a_session(tmp_path):
    login = next(
        line.split(None, 1)[1]
        for line in (ROOT / "snapper/firstboot-steps.txt").read_text().splitlines()
        if line.startswith("login ")
    )
    assert f"keys {login}\n" in run_stage(tmp_path, "gnome", account=0).stdout
    open_session = sample(tmp_path, {})
    done = run_stage(tmp_path, "gnome", account=0, serial=open_session)
    assert f"keys {login}\n" not in done.stdout and "already open" in done.stdout


def test_the_steps_follow_the_wizard(tmp_path):
    lines = (ROOT / "snapper/firstboot-steps.txt").read_text().splitlines()
    steps = {
        line.split()[0]: line.split()[1:] for line in lines if line and not line.startswith("#")
    }
    # init_step.dart of ubuntu-desktop-provision, then the login screen. The
    # image shows no eula page (run 52857247839).
    order = "locale accessibility keyboard network account pro timezone telemetry login"
    assert list(steps) == order.split()
    # A page starts on its heading, where Enter does nothing.
    for label, keys in steps.items():
        if label != "login":
            assert keys[0] in ("tab", "shift+tab"), label
    # Except after the locale page: its hidden heading keeps the focus, so one
    # shift+tab only reaches the accessibility heading (run 52826744447).
    assert steps["accessibility"] == ["shift+tab", "shift+tab", "ret"]
    # No layout is preselected and Next stays disabled until one is (run
    # 52857247839). Type to pick an English one: a space would select the
    # focused row first, and a non-Latin layout would garble the account.
    keyboard = steps["keyboard"]
    assert keyboard[:3] == ["tab", "text:english", "wait:3"]
    assert keyboard[3:] == ["shift+tab", "shift+tab", "ret"]


def test_other_desktops_are_skipped(tmp_path):
    done = run_stage(tmp_path, "kde", account=1)
    assert done.returncode == 0 and "skipped" in done.stdout and "installed" not in done.stdout
