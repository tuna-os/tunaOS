"""The btrfs migrate step and its Varlink service, io.tunaos.Install.Migrate (tunaOS#4908).

btrfs, lsblk, findmnt and pkcheck are fakes on PATH: no root and no block
device is needed. A VM run must still prove the kernel side.
"""

import json
import os
import re
import runpy
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

MEDIUM = Path(__file__).resolve().parents[1] / "installer-medium"
UNITS = MEDIUM / "live/usr/lib/systemd/system"
SERVICE = MEDIUM / "live/usr/libexec/medium-migrate-varlink"
SCRIPT = MEDIUM / "hooks/medium-migrate-btrfs"
INITRD = MEDIUM / "hooks/initrd-90medium-install"
IFACE = "io.tunaos.Install.Migrate"

FAKES = {
    # `btrfs` logs each call. `device remove <seed>` waits for the file `go`.
    "btrfs": """
echo "$*" >>"$T/calls"
case "$*" in
*dump-super*) printf 'flags\\t\\t0x3 ( WRITTEN | %s )\\ndev_item.bytes_used\\t1000\\n' "${SEEDFLAG-SEEDING}" ;;
"filesystem show"*) echo "ERROR: not a btrfs filesystem: /usr" >&2; exit 1 ;;
"device remove /dev/vda3"*)
  if [ -e "$T/hold" ]; then while [ ! -e "$T/go" ]; do sleep 0.05; done; fi
  if [ -e "$T/fail" ]; then echo "ERROR: error removing device: No space left on device" >&2; exit 1; fi ;;
esac
""",
    "findmnt": """
case "$*" in
*FSTYPE*) echo "${ROOTFS-btrfs}" ;;
*"-o SOURCE -T /run/medium-live/"*) [ -z "${NO_HOLDER-}" ] || exit 1; echo /dev/vdc1 ;;
*"-T /sr0"*|*"-T /tunaos.iso"*) exit 1 ;;
# After the sprout, btrfs names the newest device of the file system.
*SOURCE*) if [ -e "$T/run/medium-seed-zram" ]; then echo /dev/zram7; else echo "/dev/vda3[/x]"; fi ;;
esac
""",
    # lsblk -s: the device, then what it stands on.
    "lsblk": """
for last; do :; done
case "$last" in
/dev/vda3) printf '/dev/vda3 part /sysroot\\n/dev/vda disk \\n' ;;
/dev/vda1) printf '/dev/vda1 part \\n/dev/vda disk \\n' ;;
/dev/vdb) printf '/dev/vdb disk \\n' ;;
/dev/vdb2) printf '/dev/vdb2 part /mnt\\n/dev/vdb disk \\n' ;;
/dev/mapper/root) printf '/dev/mapper/root crypt \\n/dev/vdb2 part \\n/dev/vdb disk \\n' ;;
# A Ventoy boot: the seed is on a loop device over an ISO that /dev/vdc holds.
/dev/loop0p3) printf '/dev/loop0p3 part /sysroot\\n/dev/loop0 loop \\n' ;;
/dev/vdc1) printf '/dev/vdc1 part /run/medium-live/exfat/vdc1\\n/dev/vdc disk \\n' ;;
/dev/vdc3) printf '/dev/vdc3 part \\n/dev/vdc disk \\n' ;;
/dev/sr0) printf '/dev/sr0 rom \\n' ;;
/dev/dm-0) printf '/dev/dm-0 dm \\n/dev/vdc disk \\n' ;;
*) exit 32 ;;
esac
""",
    "pkcheck": 'echo "$*" >>"$T/pkcheck"; [ ! -e "$T/deny" ]\n',
    # The device that holds the file of the loop, as the kernel knows it.
    "losetup": 'case "$*" in *BACK-MAJ:MIN*) echo "${BACK-8:33}" ;; *) exit 1 ;; esac\n',
    "modprobe": "",
    "mount": 'echo "mount $*" >>"$T/calls"\n',
}


@pytest.fixture
def live(tmp_path):
    """A live boot whose root is a sprout: seed /dev/vda3, zram 7."""
    fakes = tmp_path / "bin"
    fakes.mkdir()
    for name, body in FAKES.items():
        (fakes / name).write_text("#!/bin/sh\n" + body)
        (fakes / name).chmod(0o755)
    run = tmp_path / "run"
    run.mkdir()
    (run / "medium-seed-zram").write_text("7\n")
    (run / "medium-seed-dev").write_text("/dev/vda3\n")
    (tmp_path / "cmdline").write_text("quiet tunaos.live\n")
    (tmp_path / "meminfo").write_text("MemTotal:        7990000 kB\nMemFree:         100 kB\n")
    (tmp_path / "undo").mkdir()
    (tmp_path / "undo/complete").touch()
    env = {
        **os.environ,
        "T": str(tmp_path),
        "PATH": f"{fakes}:{os.environ['PATH']}",
        "MIGRATE_CMDLINE": str(tmp_path / "cmdline"),
        "MIGRATE_MEMINFO": str(tmp_path / "meminfo"),
        "MIGRATE_RUN": str(run),
        "MIGRATE_UNDO": str(tmp_path / "undo"),
        "MIGRATE_SCRIPT": str(SCRIPT),
        "MIGRATE_POLL": "0.05",
        "PYTHONPATH": str(Path(__file__).parent / "fixtures/btrfs_ioctl"),
        "BTRFS_TARGET": "/dev/mapper/root",
    }
    return tmp_path, env


def calls(tmp, verb="device"):
    log = tmp / "calls"
    return [c for c in log.read_text().splitlines() if c.startswith(verb)] if log.exists() else []


def migrate(env, *args):
    return subprocess.run([str(SCRIPT), *args], env=env, capture_output=True, text=True, check=False)


# --- medium-migrate-btrfs ---------------------------------------------------


def test_migrate_removes_the_recorded_seed_and_resizes_nothing(live):
    tmp, env = live
    r = migrate(env, "/dev/mapper/root")
    assert r.returncode == 0, r.stderr
    assert calls(tmp) == [
        "device add -f /dev/mapper/root /var",
        "device remove /dev/zram7 /var",
        "device remove /dev/vda3 /var",
    ]
    # `resize max` means devid 1, the seed, which is gone by then (ENODEV).
    assert not calls(tmp, "filesystem resize")


@pytest.mark.parametrize("why", ["not-live", "no-sprout", "no-record", "low-memory", "no-memtotal", "overlay"])
def test_check_refuses_a_session_that_cannot_migrate(live, why):
    tmp, env = live
    if why == "not-live":
        (tmp / "cmdline").write_text("quiet\n")
    elif why == "no-sprout":
        (tmp / "run/medium-seed-zram").unlink()
    elif why == "no-record":
        (tmp / "undo/complete").unlink()
    elif why == "low-memory":
        (tmp / "meminfo").write_text("MemTotal:        5900000 kB\n")
    elif why == "no-memtotal":
        (tmp / "meminfo").write_text("MemFree:         5900000 kB\n")
    else:
        env["ROOTFS"] = "overlay"
    for args in (["--check"], ["/dev/mapper/root"]):
        r = migrate(env, *args)
        assert r.returncode == 2 and r.stderr
    assert calls(tmp) == []


@pytest.mark.parametrize(
    "target",
    ["/dev/vdb", "/dev/vdb2", "/dev/vda1", "/dev/vda3", "/dev/absent", "/etc/passwd", "/dev/../etc/x", "--help"],
    ids=["whole-disk", "mounted", "medium-disk", "seed", "absent", "file", "dotdot", "option"],
)
def test_a_target_that_is_not_a_free_volume_is_refused(live, target):
    tmp, env = live
    r = migrate(env, "--check", target)
    assert r.returncode == 3, r.stderr
    assert calls(tmp) == []


def ventoy(tmp, env, backing):
    """The seed is on /dev/loop0, a loop device over `backing`."""
    (tmp / "run/medium-seed-dev").write_text("/dev/loop0p3\n")
    (tmp / "sys/loop0/loop").mkdir(parents=True)
    (tmp / "sys/loop0/loop/backing_file").write_text(backing + "\n")
    env["MIGRATE_SYS_BLOCK"] = str(tmp / "sys")
    env["MIGRATE_DEV"] = str(tmp / "dev")
    (tmp / "dev/block").mkdir(parents=True)
    for name in ("sr0", "vdc1"):
        (tmp / "dev" / name).touch()
    (tmp / "dev/block/8:33").symlink_to("../vdc1")


@pytest.mark.parametrize(
    "backing",
    ["/run/medium-live/exfat/vdc1/tunaos.iso", "/tunaos.iso", "/dev/dm-0"],
    ids=["iso-file", "iso-file-of-the-initrd", "ventoy-mapping"],
)
def test_the_disk_that_holds_the_iso_is_never_wiped(live, backing):
    """`device add -f` runs before medium-migrate-finish can refuse anything."""
    tmp, env = live
    ventoy(tmp, env, backing)
    for args in (["--check", "/dev/vdc3"], ["/dev/vdc3"]):
        r = migrate(env, *args)
        assert r.returncode == 3 and "on the medium" in r.stderr, r.stderr
    assert calls(tmp) == []
    # A volume on another disk is still accepted.
    r = migrate(env, "--check", "/dev/mapper/root")
    assert r.returncode == 0, r.stderr


def test_a_cd_that_the_initrd_attached_can_migrate(live):
    """Its /dev is gone, so the kernel names the drive /sr0 (run 53068581342)."""
    tmp, env = live
    ventoy(tmp, env, "/sr0")
    r = migrate(env, "/dev/mapper/root")
    assert r.returncode == 0, r.stderr
    assert "device remove /dev/loop0p3 /var" in calls(tmp)


def test_an_iso_whose_disk_cannot_be_found_stops_the_migration(live):
    tmp, env = live
    ventoy(tmp, env, "/run/medium-live/exfat/vdc1/tunaos.iso")
    r = migrate({**env, "NO_HOLDER": "1", "BACK": "0:99"}, "/dev/mapper/root")
    assert r.returncode == 2 and "holds the medium" in r.stderr, r.stderr
    assert calls(tmp) == []


# --- seed-medium.sh (build time) --------------------------------------------

SEED_FAKES = {
    "id": "echo 0\n",
    "udevadm": "",
    "losetup": 'echo "losetup $*" >>"$T/calls"; case "$1" in --find) echo "$T/loop0" ;; esac\n',
    # p1 the ESP, p2 /boot (ext4), p3 the root.
    "blkid": """
for last; do :; done
case "$*" in
*PART_ENTRY_TYPE*)
  case "$last" in
  *p1) echo C12A7328-F81F-11D2-BA4B-00A0C93EC93B ;;
  *p2) echo bc13c2ff-59e6-4262-a352-b275fd6f7172 ;;
  *) echo 4f68bce3-e8cd-4db1-96e7-fbcaf984b709 ;;
  esac ;;
*) case "$last" in *p1) echo vfat ;; *p2) echo ext4 ;; *) [ -n "$ROOTTYPE" ] || exit 2; echo "$ROOTTYPE" ;; esac ;;
esac
""",
    "btrfstune": 'echo "btrfstune $*" >>"$T/calls"\n',
    "btrfs": """
echo "btrfs $*" >>"$T/calls"
printf 'flags\\t\\t\\t0x3\\n\\t\\t\\t( WRITTEN |\\n\\t\\t\\t  %s )\\n' "$SEEDFLAG"
""",
}


def seed_medium(tmp, *args, roottype="btrfs", seedflag="SEEDING"):
    fakes = tmp / "bin"
    fakes.mkdir()
    for name, body in SEED_FAKES.items():
        (fakes / name).write_text("#!/bin/sh\n" + body)
        (fakes / name).chmod(0o755)
    for n in (1, 2, 3):
        (tmp / f"loop0p{n}").touch()
    env = {**os.environ, "T": str(tmp), "PATH": f"{fakes}:{os.environ['PATH']}",
           "ROOTTYPE": roottype, "SEEDFLAG": seedflag}
    r = subprocess.run([str(MEDIUM / "seed-medium.sh"), *args], env=env, capture_output=True, text=True, check=False)
    log = tmp / "calls"
    return r, log.read_text().splitlines() if log.exists() else []


def test_seed_medium_flags_the_root_partition_and_reads_the_flag_back(tmp_path):
    r, done = seed_medium(tmp_path, "bonito:gnome", "out.iso")
    assert r.returncode == 0, r.stderr
    root = f"{tmp_path}/loop0p3"
    assert done == [
        "losetup --find --show --partscan out.iso",
        f"btrfstune -S 1 {root}",
        f"btrfs inspect-internal dump-super {root}",
        f"losetup -d {tmp_path}/loop0",
    ]


def test_seed_medium_fails_when_the_flag_did_not_stick(tmp_path):
    r, done = seed_medium(tmp_path, "bonito:gnome", "out.iso", seedflag="OTHER")
    assert r.returncode != 0 and "SEEDING" in r.stderr
    assert done[-1] == f"losetup -d {tmp_path}/loop0"


@pytest.mark.parametrize("roottype", ["xfs", ""])
def test_seed_medium_refuses_a_root_that_is_not_btrfs(tmp_path, roottype):
    r, done = seed_medium(tmp_path, "bonito:gnome", "out.iso", roottype=roottype)
    assert r.returncode != 0 and r.stderr
    assert not [c for c in done if c.startswith("btrfstune")]
    assert done[-1] == f"losetup -d {tmp_path}/loop0"


def test_seed_medium_touches_nothing_in_a_dry_run_or_for_an_xfs_cell(tmp_path):
    r, done = seed_medium(tmp_path, "bonito:gnome", "out.iso", "--dry-run")
    assert r.returncode == 0 and "btrfstune -S 1" in r.stdout and done == []
    (tmp_path / "xfs").mkdir()
    r, done = seed_medium(tmp_path / "xfs", "albacore:gnome", "out.iso")
    assert r.returncode != 0 and "xfs" in r.stderr and done == []


# --- initrd -----------------------------------------------------------------


def initrd_seed(tmp, env):
    ctl = tmp / "sys/class/zram-control"
    ctl.mkdir(parents=True)
    (ctl / "hot_add").write_text("7\n")
    (tmp / "sys/block/zram7").mkdir(parents=True)
    for f in ("medium-seed-zram", "medium-seed-dev"):
        (tmp / "run" / f).unlink()
    return subprocess.run(
        ["sh", str(INITRD / "medium-seed-zram")],
        env={**env, "SEED_CMDLINE": env["MIGRATE_CMDLINE"], "SEED_RUN": env["MIGRATE_RUN"],
             "SEED_SYS": str(tmp / "sys")},
        capture_output=True, text=True, check=False,
    )


def test_initrd_records_the_seed_device_for_the_migrate_step(live):
    tmp, env = live
    r = initrd_seed(tmp, env)
    assert r.returncode == 0, r.stderr
    assert (tmp / "run/medium-seed-dev").read_text() == "/dev/vda3\n"
    assert (tmp / "run/medium-seed-zram").read_text() == "7\n"
    assert calls(tmp) == ["device add -f /dev/zram7 /sysroot"]


def test_initrd_leaves_a_root_that_is_no_seed_to_the_overlay(live):
    tmp, env = live
    r = initrd_seed(tmp, {**env, "SEEDFLAG": ""})
    assert r.returncode == 0, r.stderr
    assert not (tmp / "run/medium-seed-zram").exists()
    assert calls(tmp) == []


def test_the_tmpfs_overlay_does_not_hide_the_sprout():
    # Under the overlay, live writes stay in tmpfs and never reach the target.
    root = (UNITS / "medium-live-root.service").read_text()
    assert re.search(r"^ConditionPathExists=!/run/medium-seed-zram$", root, re.MULTILINE)
    seed = (INITRD / "medium-seed-zram.service").read_text()
    assert re.search(r"^Before=.*\bmedium-live-root\.service\b", seed, re.MULTILINE)


def test_initrd_carries_the_zram_module():
    text = (INITRD / "module-setup.sh").read_text()
    assert re.search(r"^installkernel\(\) \{\n(.*\n)*?\s+instmods .*\bzram\b", text, re.MULTILINE)


# --- the Varlink service ----------------------------------------------------


class Client:
    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.settimeout(10)
        self.s.connect(str(path))
        self.buf = b""

    def send(self, method, more=False, **parameters):
        msg = {"method": method, "parameters": parameters, **({"more": True} if more else {})}
        self.s.sendall(json.dumps(msg).encode() + b"\0")

    def recv(self):
        while b"\0" not in self.buf:
            chunk = self.s.recv(65536)
            assert chunk, "the service closed the connection"
            self.buf += chunk
        msg, self.buf = self.buf.split(b"\0", 1)
        return json.loads(msg)

    def call(self, method, **parameters):
        self.send(method, **parameters)
        return self.recv()


@pytest.fixture
def service(live):
    tmp, env = live
    path = tmp / "sock"
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(path))
    listener.listen(8)
    # bash, not sh: dash refuses an fd above 9 ("Bad fd number"), and a pytest
    # worker on an Ubuntu runner has that many files open.
    proc = subprocess.Popen(
        ["bash", "-c", f'exec 3<&{listener.fileno()}; exec "$0"', str(SERVICE)],
        env={**env, "LISTEN_FDS": "1"},
        pass_fds=[listener.fileno()],
    )
    yield tmp, path
    (tmp / "go").touch()
    proc.kill()
    proc.wait()
    listener.close()


def test_service_describes_itself(service):
    _, path = service
    c = Client(path)
    assert IFACE in c.call("org.varlink.service.GetInfo")["parameters"]["interfaces"]
    text = c.call("org.varlink.service.GetInterfaceDescription", interface=IFACE)["parameters"]["description"]
    assert f"interface {IFACE}\n" in text
    assert "method Run(" in text and "method Check(" in text


def test_run_streams_progress_and_ends_with_one_final_reply(service):
    tmp, path = service
    (tmp / "hold").touch()
    c = Client(path)
    c.send(f"{IFACE}.Run", more=True, target="/dev/mapper/root")
    seen = []
    while True:
        r = c.recv()
        assert "error" not in r, r
        seen.append(r["parameters"])
        if r["parameters"]["progress"] == 39:
            (tmp / "go").touch()
        if not r.get("continues"):
            break
    steps = [s["step"] for s in seen]
    assert list(dict.fromkeys(steps)) == ["add_target", "remove_sprout", "copy", "done"]
    percents = [s["progress"] for s in seen]
    assert {13, 26, 39} <= set(percents)
    assert percents == sorted(percents) and percents[-1] == 100
    assert calls(tmp)[-1] == "device remove /dev/vda3 /var"
    # polkit judged this process, with its start time and its uid.
    asked = (tmp / "pkcheck").read_text()
    assert f"--action-id {IFACE}.Run" in asked
    assert re.search(rf"--process {os.getpid()},\d+,{os.getuid()}\b", asked)


def test_unreadable_progress_is_logged_once_and_the_move_goes_on(live):
    tmp, env = live
    (tmp / "no-ioctl").touch()
    (tmp / "hold").touch()
    code = (
        "import runpy, sys, threading, pathlib\n"
        "m = runpy.run_path(sys.argv[1])['Migration']()\n"
        "threading.Timer(0.5, pathlib.Path(sys.argv[2]).touch).start()\n"
        "m.migrate('/dev/mapper/root')\n"
        "print(m.events[-1])\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", code, str(SERVICE), str(tmp / "go")],
        env=env, capture_output=True, text=True, check=True, timeout=30,
    ).stdout
    assert out.count("no progress:") == 1 and "('done', 100)" in out


def test_a_slow_watcher_still_gets_every_step():
    # The interface promises a reply for each change, however fast they come.
    migration = runpy.run_path(str(SERVICE))["Migration"]()
    for step in ("add_target", "remove_sprout", "copy"):
        migration.update(step=step)
    migration.update(step="done", progress=100)
    assert list(migration.watch()) == [("add_target", 0), ("remove_sprout", 0), ("copy", 0), ("done", 100)]


def test_run_goes_on_after_the_client_leaves_and_runs_once(service):
    tmp, path = service
    (tmp / "hold").touch()
    c = Client(path)
    c.send(f"{IFACE}.Run", more=True, target="/dev/mapper/root")
    c.recv()
    c.s.close()
    r = Client(path).call(f"{IFACE}.Run", target="/dev/mapper/root")
    assert r["error"] == f"{IFACE}.AlreadyStarted"
    (tmp / "go").touch()
    for _ in range(100):
        r = Client(path).call(f"{IFACE}.Run", target="/dev/mapper/root")
        assert r["error"] == f"{IFACE}.AlreadyStarted"
        if r["parameters"]["step"] == "done":
            break
        time.sleep(0.05)
    assert r["parameters"]["step"] == "done"
    assert len([x for x in calls(tmp) if x.startswith("device add")]) == 1


def test_a_failed_step_is_an_error_that_names_the_step(service):
    tmp, path = service
    (tmp / "fail").touch()
    r = Client(path).call(f"{IFACE}.Run", target="/dev/mapper/root")
    assert r["error"] == f"{IFACE}.Failed"
    assert r["parameters"]["step"] == "copy"
    assert "No space left" in r["parameters"]["message"]


def test_polkit_refusal_touches_nothing(service):
    tmp, path = service
    (tmp / "deny").touch()
    r = Client(path).call(f"{IFACE}.Run", target="/dev/mapper/root")
    assert r["error"] == "org.varlink.service.PermissionDenied"
    assert calls(tmp) == []


def test_bad_target_is_an_error_and_a_good_one_still_runs(service):
    _, path = service
    c = Client(path)
    assert c.call(f"{IFACE}.Run", target="/dev/vda1")["error"] == f"{IFACE}.InvalidTarget"
    assert c.call(f"{IFACE}.Run", target=7)["error"] == "org.varlink.service.InvalidParameter"
    assert c.call(f"{IFACE}.Run", target="/dev/mapper/root")["parameters"]["progress"] == 100


def test_unsupported_session_is_reported(service):
    tmp, path = service
    c = Client(path)
    assert c.call(f"{IFACE}.Check")["parameters"] == {"supported": True, "reason": None}
    (tmp / "run/medium-seed-zram").unlink()
    r = c.call(f"{IFACE}.Check")["parameters"]
    assert r["supported"] is False and r["reason"]
    assert c.call(f"{IFACE}.Run", target="/dev/mapper/root")["error"] == f"{IFACE}.NotSupported"
    assert c.call(f"{IFACE}.Nope")["error"] == "org.varlink.service.MethodNotFound"


def test_a_migration_is_not_offered_twice(service):
    _, path = service
    c = Client(path)
    assert c.call(f"{IFACE}.Run", target="/dev/mapper/root")["parameters"]["step"] == "done"
    r = c.call(f"{IFACE}.Check")["parameters"]
    assert r["supported"] is False and "started" in r["reason"]


# --- packaging --------------------------------------------------------------


def test_units_exist_only_on_the_medium_and_the_live_layer_enables_the_socket():
    for name in ("medium-migrate.socket", "medium-migrate.service"):
        text = (UNITS / name).read_text()
        assert "ConditionKernelCommandLine=tunaos.live" in text, name
        assert "ConditionPathExists=/usr/libexec/medium-migrate-btrfs" in text, name
    assert re.search(rf"^ListenStream=/run/\S+/{re.escape(IFACE)}$", (UNITS / "medium-migrate.socket").read_text(), re.MULTILINE)
    layer = (MEDIUM / "Containerfile.live").read_text()
    assert "medium-migrate.socket:sockets.target" in layer
    assert "/usr/libexec/medium-migrate-varlink" in layer
