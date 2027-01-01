#!/usr/bin/env python3
"""Install from a real medium onto virtual disks that already hold something.

The seven stages of run_e2e.py install onto an empty disk. This script covers
the disks a person really has: in use by LVM, RAID, swap or an open LUKS
volume, or shared with Windows or another Linux. It drives fishermand with the
calls of a frontend, then starts the installed disk without the medium.

Usage (root, for the loop devices of the host):
    disk_scenarios.py --medium OUT.ISO --work DIR --ssh-key KEY [--scenario NAME]

KEY.pub must exist. Every disk is a file under --work; no real disk is touched.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

import run_e2e
from driver import DriverError
from guest_checks import E2E_PASSWORD, E2E_USER
from qemu_cmd import OVMF_FILES, build_qemu_cmd
from qmp_client import Qmp

GUEST = Path(__file__).with_name("disk_scenario_guest.py")
DISK = "/dev/disk/by-id/virtio-TARGET"
OLD_PASSPHRASE = "old-volume-passphrase"
ESP = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
MSR = "e3c9e316-0b5c-4db8-817d-f92df00215ae"
BASIC = "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7"
LINUX = "0fc63daf-8483-4772-8e79-3d69d8477de4"
LINUX_ROOT = "4f68bce3-e8cd-4db1-96e7-fbcaf984b709"
SWAP = "0657fd6d-a4ab-43c4-84e5-0933c84b4f4f"
RAID = "a19d880f-05fc-4d3b-a006-743f0f84911e"
LVM = "e6d6d379-f507-44c2-a23c-238f2a3df928"
LUKS = "ca7d7ccb-63ed-4c53-861c-1742536059cc"

# Each disk: its size and its partitions as (MiB or None for the rest, type).
SCENARIOS = {
    "erase-used": {
        "size": "96G",
        "mode": "erase",
        "encryption": "luks_passphrase",
        "parts": [(2048, SWAP), (8192, RAID), (8192, LVM), (8192, LUKS)],
        "cancel": "install_os",
    },
    "beside-windows": {
        "size": "128G",
        "mode": "free_space",
        "encryption": "luks_passphrase",
        "parts": [(512, ESP), (16, MSR), (20480, BASIC)],
        "cancel": None,
    },
    "beside-linux": {
        "size": "128G",
        "mode": "free_space",
        "encryption": "luks_passphrase",
        "parts": [(512, ESP), (1024, LINUX), (20480, LINUX_ROOT)],
        # A person who cancels must be able to start again.
        "cancel": "install_os",
    },
}


def log(message):
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def sh(*cmd, **kwargs):
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, **kwargs)
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)}: {proc.returncode}: {proc.stderr.strip()[-800:]}")
    return proc.stdout


@contextmanager
def loop(image):
    dev = sh("losetup", "--find", "--show", "--partscan", str(image)).strip()
    try:
        sh("udevadm", "settle")
        yield dev
    finally:
        sh("udevadm", "settle")
        sh("losetup", "--detach", dev)


@contextmanager
def mounted(dev, options="rw"):
    point = tempfile.mkdtemp(prefix="scenario-")
    try:
        sh("mount", "-o", options, dev, point)
        try:
            yield Path(point)
        finally:
            sh("umount", point)
    finally:
        Path(point).rmdir()


def put(dev, files):
    with mounted(dev) as root:
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text)


def seed(name, raw):
    """Make the disk of a scenario in the file RAW."""
    spec = SCENARIOS[name]
    sh("truncate", "-s", spec["size"], str(raw))
    table = "label: gpt\n" + "".join(
        f"size={size}MiB, type={kind}\n" for size, kind in spec["parts"]
    )
    sh("sfdisk", "--quiet", str(raw), input=table)
    with loop(raw) as dev:
        p = [f"{dev}p{n}" for n in range(1, len(spec["parts"]) + 1)]
        if name == "erase-used":
            sh("mkswap", p[0])
            sh(
                "mdadm",
                "--create",
                "/dev/md/oldraid",
                "--run",
                "--level=1",
                "--raid-devices=2",
                "--homehost=any",
                p[1],
                "missing",
            )
            sh("mkfs.ext4", "-q", "/dev/md/oldraid")
            put("/dev/md/oldraid", {"marker": "old raid\n"})
            sh("mdadm", "--stop", "/dev/md/oldraid")
            sh("pvcreate", "-y", p[2])
            sh("vgcreate", "oldvg", p[2])
            sh("lvcreate", "-y", "-L", "4G", "-n", "data", "oldvg")
            sh("mkfs.ext4", "-q", "/dev/oldvg/data")
            put("/dev/oldvg/data", {"marker": "old lvm\n"})
            sh("vgchange", "-an", "oldvg")
            sh(
                "cryptsetup",
                "luksFormat",
                "--batch-mode",
                "--key-file=-",
                p[3],
                input=OLD_PASSPHRASE,
            )
            sh("cryptsetup", "open", "--key-file=-", p[3], "seed-luks", input=OLD_PASSPHRASE)
            sh("mkfs.ext4", "-q", "/dev/mapper/seed-luks")
            put("/dev/mapper/seed-luks", {"marker": "old encrypted\n"})
            sh("cryptsetup", "close", "seed-luks")
        elif name == "beside-windows":
            sh("mkfs.vfat", "-F", "32", "-n", "SYSTEM", p[0])
            put(
                p[0],
                {
                    "EFI/Microsoft/Boot/bootmgfw.efi": "windows boot manager\n",
                    "EFI/Microsoft/Boot/BCD": "boot configuration\n",
                },
            )
            sh("mkfs.ntfs", "--fast", "--label", "Windows", p[2])
            put(
                p[2],
                {
                    "Users/person/Documents/letter.txt": "a letter\n",
                    "Windows/System32/marker": "windows\n",
                },
            )
        else:
            sh("mkfs.vfat", "-F", "32", "-n", "ESP", p[0])
            put(
                p[0],
                {"EFI/ubuntu/shimx64.efi": "other shim\n", "EFI/ubuntu/grub.cfg": "other grub\n"},
            )
            sh("mkfs.ext4", "-q", "-L", "otherboot", p[1])
            put(p[1], {"vmlinuz-other": "other kernel\n"})
            sh("mkfs.ext4", "-q", "-L", "otherroot", p[2])
            put(p[2], {"etc/os-release": "ID=other\n", "home/person/letter.txt": "a letter\n"})


def table(dev):
    return json.loads(sh("sfdisk", "--json", dev))["partitiontable"]["partitions"]


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb", buffering=0) as stream:
        while chunk := stream.read(8 << 20):
            h.update(chunk)
    return h.hexdigest()


def snapshot(raw, count, esp):
    """The first COUNT partitions of RAW: table entry, and bytes or ESP files."""
    out = []
    with loop(raw) as dev:
        for number, part in enumerate(table(dev)[:count], 1):
            node = f"{dev}p{number}"
            entry = {
                key: str(part.get(key, "")).lower() for key in ("start", "size", "type", "uuid")
            }
            if esp and part["type"].lower() == ESP:
                # A shared ESP gets new files; the old ones must stay.
                with mounted(node, "ro") as root:
                    entry["files"] = {
                        str(f.relative_to(root)).lower(): digest(f)
                        for f in sorted(root.rglob("*"))
                        if f.is_file()
                    }
            else:
                entry["sha256"] = digest(node)
            out.append(entry)
    return out


def preserved_problems(before, after):
    problems = []
    for number, old in enumerate(before, 1):
        if number > len(after):
            problems.append(f"partition {number} is gone")
            continue
        new = after[number - 1]
        for key in ("start", "size", "type", "uuid", "sha256"):
            if key in old and old[key] != new.get(key):
                problems.append(
                    f"partition {number}: {key} changed from {old[key]} to {new.get(key)}"
                )
        for path, value in old.get("files", {}).items():
            if new.get("files", {}).get(path) != value:
                problems.append(f"partition {number}: {path} changed or is gone")
    return problems


class Machine:
    """One disk, one firmware variable store; boots the medium or the disk."""

    def __init__(self, args, work, disk):
        self.args, self.work, self.disk = args, work, disk
        self.vm = None
        code, variables = OVMF_FILES[False]
        self.code = code
        self.vars = work / "ovmf-vars.fd"
        shutil.copyfile(variables, self.vars)

    def start(self, source):
        public = Path(f"{self.args.ssh_key}.pub").read_text()
        cmd = build_qemu_cmd(
            self.args.medium,
            self.disk,
            self.work,
            self.args.ssh_port,
            source,
            self.code,
            offline=True,
            extra=run_e2e.ssh_access_args(public),
            ovmf_vars=self.vars,
            serial=f"serial-{source}.log",
            kvm=self.args.kvm,
            disk_cache="unsafe",
        )
        self.vm = subprocess.Popen(cmd)
        time.sleep(10)

    def stop(self):
        if self.vm is None:
            return
        try:
            self.root("sync; systemctl poweroff", timeout=60)
        except (subprocess.TimeoutExpired, OSError):
            pass
        run_e2e.stop(self.vm, graceful=120)
        self.vm = None

    def root(self, command, timeout=300, stdin=None):
        return run_e2e.ssh_result(
            self.args.ssh_port,
            self.args.ssh_key,
            command,
            user="root",
            timeout=timeout,
            stdin=stdin,
        )

    def screenshot(self, name):
        try:
            ppm = self.work / f"{name}.ppm"
            Qmp(self.work / "qmp.sock").screendump(ppm)
            run_e2e.to_png(ppm, ppm.with_suffix(".png"))
        except (DriverError, OSError) as exc:
            log(f"screenshot {name} failed: {exc}")


def make_busy(machine):
    """Put the old system of the erase disk in use, as a live session can."""
    script = f"""
set -x
udevadm settle
mkdir -p /run/old/raid /run/old/lvm /run/old/luks
swapon {DISK}-part1 || true
mdadm --assemble --scan || true
udevadm settle
for md in /dev/md[0-9]* /dev/md/*; do [ -e "$md" ] && mount "$md" /run/old/raid && break; done
vgchange -ay oldvg
mount /dev/oldvg/data /run/old/lvm
printf %s {OLD_PASSPHRASE} | cryptsetup open --key-file=- {DISK}-part4 oldluks
mount /dev/mapper/oldluks /run/old/luks
udevadm settle
"""
    proc = machine.root("bash -s", stdin=script)
    state = machine.root(
        f"lsblk -o NAME,TYPE,FSTYPE,MOUNTPOINTS $(readlink -f {DISK}); swapon --show"
    ).stdout
    log(f"old system in the live session:\n{state}")
    missing = [
        w for w in ("/run/old/raid", "/run/old/lvm", "/run/old/luks", "[SWAP]") if w not in state
    ]
    if missing:
        raise RuntimeError(f"the setup did not put {missing} in use:\n{proc.stderr[-3000:]}")


def install(machine, spec, cancel=None):
    """One Install call; returns the events and the cancel reply."""
    disk = machine.root(f"readlink -f {DISK}").stdout.strip()
    encryption = {"type": spec["encryption"]}
    if spec["encryption"] != "none":
        encryption["passphrase"] = E2E_PASSWORD
    request = {
        "config": {"disk": disk, "installMode": spec["mode"], "encryption": encryption},
        "target": {
            "user": {
                "username": E2E_USER,
                "fullName": "Tester",
                "password": E2E_PASSWORD,
                "admin": True,
            },
            "hostname": "tunae2e",
            "locale": "en_US.UTF-8",
            "keymap": "us",
            "timeZone": "Europe/Berlin",
        },
        "cancel": cancel,
    }
    encoded = base64.b64encode(json.dumps(request).encode()).decode()
    proc = machine.root(f"python3 - {encoded}", timeout=2400, stdin=GUEST.read_text())
    replies = [json.loads(line) for line in proc.stdout.splitlines() if line.startswith("{")]
    last_step = None
    for reply in replies:
        # One line per step and every terminal event; progress is noise.
        if reply.get("event") != "progress" or reply.get("stepId") != last_step:
            log(f"  {json.dumps(reply)[:600]}")
        last_step = reply.get("stepId", last_step)
    if not replies:
        raise RuntimeError(f"no reply from fishermand: {proc.stderr[-2000:]}")
    return replies


def last_event(replies):
    events = [r for r in replies if "event" in r or "error" in r]
    return events[-1] if events else {}


def journal(machine):
    out = machine.root(
        "journalctl -b --no-pager -u fishermand -u systemd-repart | tail -n 150"
    ).stdout
    log(f"fishermand journal:\n{out}")


def leftovers(machine):
    """What of the target disk is still mounted, mapped or swapped on."""
    out = machine.root(f"lsblk -nrpo NAME,TYPE,MOUNTPOINTS $(readlink -f {DISK})").stdout
    return [
        line
        for line in out.splitlines()
        if len(line.split()) > 2 or line.split()[1] not in ("disk", "part")
    ]


def run_live(machine, name, spec, problems):
    machine.start("usb")
    run_e2e.wait_ssh(machine.args.ssh_port, machine.args.ssh_key, vm=machine.vm)
    machine.root(
        "for i in $(seq 90); do [ -S /run/fisherman/io.tunaos.Fisherman ] && break; sleep 2; done"
    )
    if name == "erase-used":
        make_busy(machine)
    before = machine.root(f"sfdisk --dump $(readlink -f {DISK})").stdout

    log("cancel while fishermand checks the disks")
    replies = install(machine, spec, cancel="check")
    end = last_event(replies)
    changed = machine.root(f"sfdisk --dump $(readlink -f {DISK})").stdout != before
    if end.get("event") != "cancelled":
        problems.append(f"early cancel: the install ended with {end}")
        journal(machine)
    elif end.get("overallPct"):
        # The check ended before the Cancel arrived, so this cancel was later.
        log(f"the check was over before the Cancel; table changed: {changed}")
    elif changed:
        raise RuntimeError("early cancel: the partition table changed")

    if spec["cancel"]:
        log(f"cancel during {spec['cancel']}, then start again")
        replies = install(machine, spec, cancel=spec["cancel"])
        end = last_event(replies)
        if end.get("event") != "cancelled":
            problems.append(f"cancel during {spec['cancel']}: the install ended with {end}")
            journal(machine)
        if left := leftovers(machine):
            problems.append(f"after cancel the disk is still in use: {left}")

    log("install")
    end = last_event(install(machine, spec))
    if end.get("event") != "complete":
        journal(machine)
        log(machine.root(f"sfdisk --dump $(readlink -f {DISK}); lsblk -f").stdout)
        raise RuntimeError(f"the install ended with {end}")
    if left := leftovers(machine):
        problems.append(f"after the install the disk is still in use: {left}")


def run_installed(machine, name, spec, problems):
    machine.start("disk")
    typed = [0.0]

    def unlock():
        if spec["encryption"] == "none" or time.monotonic() - typed[0] < 45:
            return
        if run_e2e.type_disk_passphrase(
            Qmp(machine.work / "qmp.sock"), machine.work / "unlock.ppm"
        ):
            typed[0] = time.monotonic()

    ok, out = run_e2e.wait_installed_system(machine.args, unlock=unlock)
    if not ok:
        machine.screenshot("boot-failed")
        serial = machine.work / "serial-disk.log"
        tail = serial.read_text(errors="replace")[-4000:] if serial.exists() else ""
        raise RuntimeError(f"the installed system did not start: {out}\n{tail}")
    facts = machine.root(
        f"hostname; id -nG {E2E_USER}; systemctl is-system-running; systemctl --failed --no-legend --plain; "
        "lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINTS; efibootmgr"
    ).stdout
    log(f"installed system started:\n{out}\n{facts}")
    lines = facts.splitlines()
    if not lines or lines[0] != "tunae2e":
        problems.append(f"the hostname is {lines[:1]}")
    if len(lines) < 2 or "wheel" not in lines[1].split() and "sudo" not in lines[1].split():
        problems.append(f"the account {E2E_USER} is missing or is no admin: {lines[1:2]}")


def run_scenario(args, name):
    spec = SCENARIOS[name]
    work = Path(args.work) / name
    work.mkdir(parents=True, exist_ok=True)
    raw, disk = work / "disk.raw", work / "disk.qcow2"
    problems = []
    keep = 0 if spec["mode"] == "erase" else len(spec["parts"])
    seed(name, raw)
    before = snapshot(raw, keep, esp=True) if keep else []
    sh("qemu-img", "convert", "-O", "qcow2", str(raw), str(disk))
    raw.unlink()
    machine = Machine(args, work, disk)
    try:
        run_live(machine, name, spec, problems)
        machine.stop()
        run_installed(machine, name, spec, problems)
        machine.stop()
        if keep:
            sh("qemu-img", "convert", "-O", "raw", str(disk), str(raw))
            after = snapshot(raw, keep, esp=True)
            problems += preserved_problems(before, after)
    except Exception:  # noqa: BLE001 - one scenario must not hide the next
        traceback.print_exc()
        problems.append(f"stopped: {traceback.format_exc(limit=1).strip().splitlines()[-1]}")
        machine.screenshot("failed")
    finally:
        machine.stop()
        raw.unlink(missing_ok=True)
        disk.unlink(missing_ok=True)
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--medium", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--ssh-key", required=True)
    parser.add_argument("--ssh-port", type=int, default=2222)
    parser.add_argument("--no-kvm", dest="kvm", action="store_false")
    parser.add_argument("--scenario", action="append", choices=sorted(SCENARIOS))
    args = parser.parse_args(argv)
    results = {}
    for name in args.scenario or SCENARIOS:
        log(f"===== {name} =====")
        results[name] = run_scenario(args, name)
    (Path(args.work) / "results.json").write_text(json.dumps(results, indent=2))
    log("===== results =====")
    for name, problems in results.items():
        log(f"{name}: {'pass' if not problems else 'FAIL'}")
        for problem in problems:
            log(f"  - {problem}")
    return 1 if any(results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
