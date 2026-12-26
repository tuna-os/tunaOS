"""medium-exfat.sh: find the partitions of an ISO that sits on an exFAT disk (tunaOS#5908).

Ventoy's ISO mode leaves Linux with the ISO as a file. The disk tools are fakes
on PATH: an "ISO" is a file that holds the UUID of its root partition.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[1] / "installer-medium/live/usr/lib/dracut/modules.d/90medium-sr0"
ROOT_UUID = "4dda7019-b333-4c46-a7f2-4225889b2805"
PART_UUID = "cef789bc-ac63-40ae-9b15-96aceeb95e86"

FAKES = {
    "losetup": """
echo "losetup $*" >>"$T/calls"
[ "$1" != --detach ] || { rm -f "$2"p1; exit 0; }
for src; do :; done
n=$(cat "$T/n" 2>/dev/null || echo 0); echo $((n + 1)) >"$T/n"
cp "$src" "$T/dev/loop${n}p1"
# udev links the root when a partition that holds it appears.
touch "$T/dev/disk/by-uuid/$(cat "$src")"
echo "$T/dev/loop$n"
""",
    "udevadm": """
for a; do case "$a" in --name=*) f="${a#--name=}" ;; esac; done
[ "$1" = info ] || exit 0
echo "ID_FS_UUID=$(cat "$f")"
echo "ID_PART_ENTRY_UUID=$(cat "$f")"
""",
    "mount": 'echo "mount $*" >>"$T/calls"; for a; do dev="${last-}"; last="$a"; done; cp -r "$T/host/." "$last"',
    "umount": 'echo "umount $*" >>"$T/calls"; rm -rf "${1:?}"/*',
    # A real, short pause: two instances must overlap.
    "sleep": 'exec /bin/sleep 0.01',
}


@pytest.fixture
def disk(tmp_path):
    fakes = tmp_path / "bin"
    fakes.mkdir()
    for name, body in FAKES.items():
        (fakes / name).write_text(f"#!/bin/sh\n{body}\n")
        (fakes / name).chmod(0o755)
    (tmp_path / "dev/disk/by-uuid").mkdir(parents=True)
    (tmp_path / "host").mkdir()

    def start(arg):
        return subprocess.Popen(
            ["sh", str(MODULE / "medium-exfat.sh"), arg], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={
                "PATH": f"{fakes}:{os.environ['PATH']}", "T": str(tmp_path), "MEDIUM_DEV": str(tmp_path / "dev"),
                "MEDIUM_CMDLINE": str(tmp_path / "cmdline"), "MEDIUM_RUN": str(tmp_path / "run"),
            },
        )

    def run(cmdline=f"ro tunaos.live root=UUID={ROOT_UUID}", arg="sda1", also=()):
        # One write, before any instance: a rewrite for each instance let a running
        # one read half of the line.
        (tmp_path / "cmdline").write_text(cmdline + "\n")
        procs = [start(name) for name in (arg, *also)]
        results = []
        for proc in procs:
            out, err = proc.communicate(timeout=60)
            results.append(subprocess.CompletedProcess(proc.args, proc.returncode, out, err))
        done = max(results, key=lambda r: r.returncode)
        log = tmp_path / "calls"
        return done, log.read_text().splitlines() if log.exists() else []

    return tmp_path, run


def attached(calls):
    """The sources that are still attached at the end, in order."""
    out = []
    for call in calls:
        if call.startswith("losetup --detach"):
            out.pop()
        elif call.startswith("losetup "):
            out.append(call.split(" --show ", 1)[1])
    return out


@pytest.mark.parametrize("name", ["tunaos.iso", "isos/live/My Medium.ISO"])
def test_only_the_iso_that_holds_the_root_stays_attached(disk, name):
    tmp, run = disk
    (tmp / "host/aaa-other.iso").write_text("another-uuid")
    (tmp / "host" / name).parent.mkdir(parents=True, exist_ok=True)
    (tmp / "host" / name).write_text(ROOT_UUID)
    done, calls = run()
    assert done.returncode == 0, done.stderr
    assert attached(calls) == [str(tmp / "run/exfat/sda1" / name)]
    # The host partition is never writable, and it stays mounted under the loop.
    assert [c for c in calls if c.startswith("mount")] == [f"mount -t exfat -o ro {tmp}/dev/sda1 {tmp}/run/exfat/sda1"]
    assert all("--read-only --partscan" in c for c in calls if "--show" in c)
    assert not [c for c in calls if c.startswith("umount")]


def test_a_disk_without_the_medium_is_left_unmounted(disk):
    tmp, run = disk
    (tmp / "host/other.iso").write_text("another-uuid")
    done, calls = run()
    assert done.returncode == 0, done.stderr
    assert attached(calls) == []
    assert calls[-1] == f"umount {tmp}/run/exfat/sda1"


def test_a_root_partuuid_is_matched_too(disk):
    tmp, run = disk
    (tmp / "host/tunaos.iso").write_text(PART_UUID)
    done, calls = run(f"root=PARTUUID={PART_UUID} tunaos.live")
    assert done.returncode == 0, done.stderr
    assert len(attached(calls)) == 1


@pytest.mark.parametrize("how", ["root-present", "no-root-argument"])
def test_nothing_is_touched_when_there_is_nothing_to_find(disk, how):
    tmp, run = disk
    (tmp / "host/tunaos.iso").write_text(ROOT_UUID)
    if how == "root-present":
        # A USB (dd) or CD boot: the kernel or medium-sr0 supplied the root.
        (tmp / "dev/disk/by-uuid" / ROOT_UUID).touch()
        done, calls = run()
    else:
        done, calls = run("tunaos.live composefs=abc")
    assert done.returncode == 0, done.stderr
    assert calls == []


def test_a_mapped_ventoy_device_is_used_before_the_file_system(disk):
    tmp, run = disk
    (tmp / "dev/mapper").mkdir()
    (tmp / "dev/mapper/ventoy").write_text(ROOT_UUID)
    done, calls = run(arg="dm-0")
    assert done.returncode == 0, done.stderr
    assert attached(calls) == [str(tmp / "dev/mapper/ventoy")]
    assert not [c for c in calls if c.startswith("mount")]


def as_systemd(word, instance):
    """Expand the instance specifiers: %I unescapes, which turns "-" into "/"."""
    return word.replace("%i", instance).replace("%I", instance.replace("-", "/"))


def test_a_mapped_device_without_the_root_is_never_mounted(disk):
    tmp, run = disk
    (tmp / "dev/mapper").mkdir()
    (tmp / "dev/mapper/ventoy").write_text("another-uuid")
    unit = (MODULE / "medium-exfat@.service").read_text()
    exec_start = next(line for line in unit.splitlines() if line.startswith("ExecStart="))
    done, calls = run(arg=as_systemd(exec_start.split()[1], "dm-0"))
    assert done.returncode == 0, done.stderr
    assert attached(calls) == []
    assert not [c for c in calls if c.startswith("mount")]
    description = next(line for line in unit.splitlines() if line.startswith("Description="))
    assert "dm-0" in as_systemd(description, "dm-0")


def test_icefish_is_asked_only_for_units_it_defines():
    """medium-live.nix puts a rules file of this module into the NixOS initrd."""
    nix = (MODULE.parents[6] / "icefish/modules/medium-live.nix").read_text()
    read = re.findall(r'\$\{sr0Dir\}/([\w-]+\.rules)', nix)
    assert read
    for name in read:
        for unit in re.findall(r'SYSTEMD_WANTS\}\+="([\w-]+@)', (MODULE / name).read_text()):
            assert f'services."{unit}"' in nix, f"{name} wants {unit}"


@pytest.mark.parametrize("how", ["ventoy-mapping", "two-copies"])
def test_two_instances_attach_the_medium_once(disk, how):
    """udev starts one instance for each exFAT partition and one for the mapping."""
    tmp, run = disk
    if how == "ventoy-mapping":
        (tmp / "dev/mapper").mkdir()
        (tmp / "dev/mapper/ventoy").write_text(ROOT_UUID)
        other = "dm-0"
    else:
        (tmp / "host/tunaos.iso").write_text(ROOT_UUID)
        other = "sdb1"
    done, calls = run(also=[other])
    assert done.returncode == 0, done.stderr
    assert len(attached(calls)) == 1, calls
    assert not (tmp / "run/lock").exists()


def test_the_lock_holds_where_mkdir_accepts_an_existing_directory(disk):
    """uutils mkdir without -p can report success for a directory another process just made."""
    tmp, run = disk
    mkdir = tmp / "bin/mkdir"
    mkdir.write_text('#!/bin/sh\nfor last; do :; done\n/bin/mkdir "$@" 2>/dev/null || [ -d "$last" ]\n')
    mkdir.chmod(0o755)
    # A slow attach, so that the second instance arrives while the first one searches.
    losetup = tmp / "bin/losetup"
    losetup.write_text(losetup.read_text().replace('cp "$src"', '/bin/sleep 0.5\ncp "$src"'))
    (tmp / "host/tunaos.iso").write_text(ROOT_UUID)
    done, calls = run(also=["sdb1"])
    assert done.returncode == 0, done.stderr
    assert len(attached(calls)) == 1, calls
    assert not (tmp / "run/lock").exists()


def test_the_command_line_is_written_once_for_all_instances(disk, monkeypatch):
    """A rewrite beside a running instance lets it read half of the line."""
    tmp, run = disk
    (tmp / "host/tunaos.iso").write_text(ROOT_UUID)
    written = []
    write_text = Path.write_text
    monkeypatch.setattr(Path, "write_text", lambda path, text: written.append(path.name) or write_text(path, text))
    run(also=["sdb1"])
    assert written.count("cmdline") == 1


def test_the_lock_is_released_when_no_medium_is_found(disk):
    tmp, run = disk
    (tmp / "host/other.iso").write_text("another-uuid")
    done, calls = run(also=["sdb1"])
    assert done.returncode == 0, done.stderr
    assert attached(calls) == []
    assert not (tmp / "run/lock").exists()


def test_the_initrd_starts_the_search_for_exfat_and_ventoy_devices():
    rules = (MODULE / "61-medium-exfat.rules").read_text()
    wants = 'ENV{SYSTEMD_WANTS}+="medium-exfat@%k.service"'
    matched = [line for line in rules.splitlines() if wants in line]
    assert any('ENV{ID_FS_TYPE}=="exfat"' in line for line in matched)
    assert any('ATTR{dm/name}=="ventoy"' in line for line in matched)
    setup = (MODULE / "module-setup.sh").read_text()
    assert 'inst_rules "$moddir/61-medium-exfat.rules"' in setup
    assert "exfat" in setup.split("installkernel()", 1)[1]
    for tool in ("mount", "umount", "mkdir", "rm", "sleep"):
        assert tool in setup.split("inst_multiple", 1)[1].split("\n", 1)[0].split(), tool
