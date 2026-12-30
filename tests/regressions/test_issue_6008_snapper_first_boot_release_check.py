"""tunaOS#6008: nothing booted the release image, so its first boot was unproven.

The gate image has an autologin account and never shows the setup wizard.
`ci.sh firstboot` installs the release image, drives the wizard with QMP keys
and looks for the account on the disk. These tests hold that the workflow runs
it on the release image and that the stage puts no account there.
"""

import json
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
    assert at > next(i for i, s in enumerate(steps) if s.get("name", "").startswith("Build the release image"))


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


def test_every_step_is_a_label_and_keys():
    lines = (ROOT / "snapper/firstboot-steps.txt").read_text().splitlines()
    steps = [line.split() for line in lines if line and not line.startswith("#")]
    assert steps and all(len(step) >= 2 for step in steps)
    assert {"keyboard", "network", "account", "login"} <= {step[0].split("-")[0] for step in steps}


def run_stage(tmp_path, desktop, account):
    """The real stage, with the VM, the disk and the sleeps replaced."""
    stubs = f"""set -euo pipefail
W={tmp_path} EV={tmp_path}/evidence HERE={ROOT}/snapper VARIANT=release DESKTOP={desktop} BOOT_MINUTES=1
log() {{ :; }}
sleep() {{ wait; SECONDS=$((SECONDS + $1)); }}
shot() {{ :; }}
sendkeys() {{ :; }}
python3() {{ :; }}
install_disk() {{ echo "installed $DISK"; }}
qemu_setup() {{ accel=() fw=(); }}
disk_has_account() {{ return {0 if account else 1}; }}
qemu-system-x86_64() {{ : >"$EV/serial.log"; }}
kill() {{ :; }}
"""
    names = ("probe_credentials", "frame", "firstboot")
    script = stubs + "\n".join(function(n) for n in names) + "\nfirstboot"
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)


def test_the_stage_runs_to_the_account_check(tmp_path):
    done = run_stage(tmp_path, "gnome", account=True)
    assert done.returncode == 0, done.stderr
    assert "disk-firstboot.raw" in done.stdout
    frames = (tmp_path / "evidence/firstboot/frames.log").read_text()
    assert "001-" in frames and "account-before" in frames and "top-bar" in frames


def test_a_wizard_without_an_account_fails(tmp_path):
    done = run_stage(tmp_path, "gnome", account=False)
    assert done.returncode != 0 and "no account" in done.stderr


def test_other_desktops_are_skipped(tmp_path):
    done = run_stage(tmp_path, "kde", account=False)
    assert done.returncode == 0 and "skipped" in done.stdout and "installed" not in done.stdout
