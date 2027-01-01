"""medium-migrate-finish: boot files for a disk that the live system moved to (tunaOS#4908).

The disk tools are fakes on PATH, and a "mounted" file system is a directory
tree. post_finish.py is the real one. A VM run must still prove the boot.
"""

import os
import subprocess
from pathlib import Path

import pytest

MEDIUM = Path(__file__).resolve().parents[1] / "installer-medium"
SCRIPT = MEDIUM / "hooks/medium-migrate-finish"
OLD = "11111111-1111-4111-8111-111111111111"
NEW = "22222222-2222-4222-8222-222222222222"
LUKS = "33333333-3333-4333-8333-333333333333"
ENTRY = "title Bonito (ostree:0)\nversion 1\noptions root=UUID={u} rw ostree=/x\nlinux /ostree/v\n"

FAKES = {
    "losetup": "echo 8:33",
    "findmnt": 'case "$*" in *FSTYPE*) echo "${ROOTFS-btrfs}" ;; *SOURCE*) [ -n "${HOST_SOURCE-}" ] || exit 1; echo "$HOST_SOURCE" ;; *) echo /var ;; esac',
    "btrfs": """
echo "btrfs $*" >>"$T/calls"
# `filesystem show` reads every btrfs mount, and stops at a /usr that a system
# extension covers (run 51502784899). Only a command for one path works.
case "$*" in "device stats"*) ;; *) echo "ERROR: not a btrfs filesystem: /usr" >&2; exit 1 ;; esac
for d in ${DEVICES-/dev/mapper/root}; do printf '[%s].write_io_errs    0\\n[%s].read_io_errs     0\\n' "$d" "$d"; done
[ -z "${STATS_FAIL-}" ] || exit 1
""",
    # The medium is /dev/sda (ESP 1, /boot 2, root 3) or the loop of a CD; the
    # target is /dev/vdb (ESP 1, /boot 2, LUKS 3).
    "lsblk": """
for last; do :; done
case "$*" in
*NAME,TYPE*) case "$last" in
  /dev/mapper/root) printf '/dev/mapper/root crypt\\n/dev/vdb3 part\\n/dev/vdb disk\\n' ;;
  /dev/loop0p3) printf '/dev/loop0p3 part\\n/dev/loop0 loop\\n' ;;
  /dev/sr0) echo "$last rom" ;;
  /dev/dm-0) printf '/dev/dm-0 dm\\n/dev/vdc disk\\n' ;;
  /dev/sda|/dev/vdb|/dev/vdc) echo "$last disk" ;;
  /dev/sd*|/dev/vdb?|/dev/vdc?) printf '%s part\\n%s disk\\n' "$last" "${last%?}" ;;
  *) exit 32 ;;
  esac ;;
*NAME,PARTTYPE*)
  case "$last" in /dev/loop*) p=p ;; *) p= ;; esac
  echo "$last "
  echo "$last${p}1 C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
  case "$last" in /dev/vdb) boot="${TARGET_BOOT-1}" ;; *) boot="${MEDIUM_BOOT-1}" ;; esac
  [ -z "$boot" ] || echo "$last${p}2 bc13c2ff-59e6-4262-a352-b275fd6f7172"
  echo "$last${p}3 4f68bce3-e8cd-4db1-96e7-fbcaf984b709" ;;
*NAME,MOUNTPOINT*) echo "$last ${MOUNTED-}"; [ -z "${HOLDER-}" ] || echo "$HOLDER " ;;
*MOUNTPOINT*) case "$last" in *2) echo "${MEDIUM_MOUNT-}" ;; *) echo ;; esac ;;
*SIZE*) case "$last" in /dev/vdb2) echo "${TARGET_SIZE-2000}" ;; *) echo 2000 ;; esac ;;
esac
""",
    "blkid": """
for last; do :; done
case "$*" in
*"-s TYPE"*) echo "${CONTAINER-crypto_LUKS}" ;;
*) case "$last" in /dev/vdb3) echo "$LUKS" ;; /dev/mapper/root) echo "$NEW" ;; *) echo "$OLD" ;; esac ;;
esac
""",
    "cryptsetup": """
echo "cryptsetup $*" >>"$T/calls"
[ -z "${DUMP_FAIL-}" ] || exit 1
[ "$*" = "luksDump /dev/vdb3" ] && printf 'Tokens:\n'
for t in ${TOKENS-}; do printf '  0: %s\n\tKeyslot:    1\n' "$t"; done
printf 'Digests:\n  0: pbkdf2\n'
""",
    "dd": """
echo "dd $*" >>"$T/calls"
for a; do case "$a" in if=*) from="${a#if=}" ;; of=*) to="${a#of=}" ;; esac; done
name() { case "$1" in *1) echo esp ;; *2) echo boot ;; esac; }
case "$to" in /dev/vdb?) cp -a "$T/medium/$(name "$from")" "$T/disk/$(name "$to")" ;; *) exit 1 ;; esac
""",
    # A mount is a link to the tree that stands for the partition.
    "mount": """
echo "mount $*" >>"$T/calls"
for a; do dev="${last-}"; last="$a"; done
case "$dev" in /dev/mapper/root) tree=root ;; /dev/vdb2) tree=boot ;; /dev/vdb1) tree=esp ;;
/dev/sda1|/dev/loop0p1) tree=../medium/esp; [ -z "${NO_VFAT-}" ] || exit 32 ;;
/dev/sda2|/dev/loop0p2) tree=../medium/boot ;; *) exit 1 ;; esac
rmdir "$last" && ln -s "$T/disk/$tree" "$last"
""",
    "umount": 'echo "umount $*" >>"$T/calls"; [ -L "$1" ] && rm "$1" && mkdir "$1"',
    "unshare": 'echo "unshare $*" >>"$T/calls"; while [ "$1" != -- ]; do shift; done; shift; exec "$@"',
    "efibootmgr": 'echo "efibootmgr $*" >>"$T/calls"; [ -z "${NO_EFIVARS-}" ]',
    "btrfstune": 'echo "btrfstune $*" >>"$T/calls"',
    # The objects of the fixture have no verity yet; `digest` agrees with the name.
    "fsverity": """
echo "fsverity $*" >>"$T/calls"
for last; do :; done
case "$1" in measure) exit 1 ;; digest) d="${last%/*}"; echo "${d##*/}${last##*/}" ;; esac
""",
    "sync": 'echo sync >>"$T/calls"',
}


@pytest.fixture
def moved(tmp_path):
    """A live session that already runs from /dev/mapper/root on /dev/vdb."""
    fakes = tmp_path / "bin"
    fakes.mkdir()
    for name, body in FAKES.items():
        (fakes / name).write_text(f"#!/bin/sh\n{body}\n")
        (fakes / name).chmod(0o755)
    boot, esp = tmp_path / "medium/boot", tmp_path / "medium/esp"
    (boot / "loader.0/entries").mkdir(parents=True)
    (boot / "loader").symlink_to("loader.0")
    entries = boot / "loader/entries"
    (entries / "ostree-1.conf").write_text(ENTRY.format(u=OLD))
    (entries / "medium-live.conf").write_text(ENTRY.format(u=OLD).replace(" rw", " ro tunaos.live"))
    (boot / "grub2").mkdir()
    (boot / "grub2/custom.cfg").write_text('# x\nset default="medium-live"\n')
    (esp / "EFI/BOOT").mkdir(parents=True)
    (esp / "EFI/BOOT/BOOTX64.EFI").write_text("shim")
    (esp / "EFI/BOOT/BOOTAA64.EFI").write_text("shim")
    (esp / "EFI/tunaos-live").mkdir()
    (esp / "EFI/tunaos-live/vmlinuz").write_text("k")
    (tmp_path / "disk/root/boot").mkdir(parents=True)
    etc = tmp_path / "disk/root/ostree/deploy/default/deploy/abc.0/etc"
    etc.mkdir(parents=True)
    (etc / "fstab").write_text(f"UUID={OLD} / btrfs defaults 0 0\n")
    (tmp_path / "run").mkdir()
    (tmp_path / "run/medium-seed-dev").write_text("/dev/sda3\n")
    (tmp_path / "cmdline").write_text("quiet tunaos.live\n")

    def run(*args, **env):
        done = subprocess.run(
            [str(SCRIPT), *args], capture_output=True, text=True, check=False, timeout=60,
            env={
                "PATH": f"{fakes}:{os.environ['PATH']}", "T": str(tmp_path), "OLD": OLD, "NEW": NEW, "LUKS": LUKS,
                "MIGRATE_CMDLINE": str(tmp_path / "cmdline"), "MIGRATE_RUN": str(tmp_path / "run"),
                "MEDIUM_POST_FINISH": str(MEDIUM / "hooks/post_finish.py"),
                "MEDIUM_VERITY_HOOK": str(MEDIUM / "hooks/post.d/30-medium-composefs-verity"),
                "MIGRATE_SYS_BLOCK": str(tmp_path / "sys"), "MIGRATE_DEV": str(tmp_path / "dev"), **env,
            },
        )
        log = tmp_path / "calls"
        return done, log.read_text().splitlines() if log.exists() else []

    return tmp_path, run


def writes(calls):
    """The calls that can change a disk. A read-only mount of the medium cannot."""
    reads = ("mount -t ext4 -o ro,noload ", "mount -t vfat -o ro ")
    return [
        c for c in calls if c.split()[0] in ("dd", "mount", "efibootmgr", "btrfstune") and not c.startswith(reads)
    ]


def tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_the_target_gets_boot_files_that_name_the_new_root(moved):
    tmp, run = moved
    before = tree(tmp / "medium")
    done, calls = run("/dev/vdb")
    assert done.returncode == 0, done.stderr
    entries = tmp / "disk/boot/loader/entries"
    assert [p.name for p in entries.iterdir()] == ["ostree-1.conf"]
    text = (entries / "ostree-1.conf").read_text()
    # The old UUID is of the seed, the new one of the live file system.
    assert f"root=UUID={NEW}" in text and f"rd.luks.uuid={LUKS}" in text and OLD not in text
    fstab = next((tmp / "disk/root").glob("ostree/deploy/*/deploy/*/etc/fstab")).read_text()
    assert NEW in fstab and OLD not in fstab
    assert "medium-live" not in (tmp / "disk/boot/grub2/custom.cfg").read_text()
    assert not (tmp / "disk/esp/EFI/tunaos-live").exists()
    assert (tmp / "disk/esp/EFI/BOOT/BOOTX64.EFI").exists()
    # The medium is only read, and a mounted btrfs keeps its UUID.
    assert tree(tmp / "medium") == before
    assert all(" of=/dev/vdb" in c for c in calls if c.startswith("dd "))
    assert not [c for c in calls if c.startswith("btrfstune")]


@pytest.mark.parametrize("dry", [[], ["--dry-run"]], ids=["real", "dry"])
@pytest.mark.parametrize("tokens, tpm", [("", False), ("systemd-recovery", False), ("systemd-tpm2", True)])
def test_the_tpm_option_needs_a_tpm_token_in_the_luks_header(moved, dry, tokens, tpm):
    _, run = moved
    done, calls = run(*dry, "/dev/vdb", TOKENS=tokens)
    assert done.returncode == 0, done.stderr
    line = next(text for text in done.stdout.splitlines() if text.startswith("+ python3"))
    assert ("--tpm2" in line.split()) is tpm
    # The option reaches post_finish.py. Nothing is enrolled here.
    assert dry or ("tpm2-device=auto" in done.stdout) is tpm
    assert [c for c in calls if c.startswith("cryptsetup")] == ["cryptsetup luksDump /dev/vdb3"]


def test_the_mounts_are_private_and_gone_at_the_end(moved):
    tmp, run = moved
    done, calls = run("/dev/vdb")
    assert done.returncode == 0, done.stderr
    assert calls[0].startswith("unshare --mount --propagation private")
    assert not [c for c in calls if c.startswith("mount") and "/sysroot" in c]
    assert [p.name for p in (tmp / "run").iterdir()] == ["medium-seed-dev"]
    assert "sync" in calls


def _loop_over(tmp, backing):
    """The seed is on /dev/loop0, a loop device over `backing`."""
    (tmp / "run/medium-seed-dev").write_text("/dev/loop0p3\n")
    (tmp / "sys/loop0/loop").mkdir(parents=True)
    (tmp / "sys/loop0/loop/backing_file").write_text(backing + "\n")
    (tmp / "dev/block").mkdir(parents=True)
    for name in ("sr0", "vdc1"):
        (tmp / "dev" / name).touch()
    (tmp / "dev/block/8:33").symlink_to("../vdc1")


def test_a_cd_medium_is_read_through_its_loop_device(moved):
    tmp, run = moved
    _loop_over(tmp, "/sr0")  # the initrd attached it from its own /dev
    done, calls = run("/dev/vdb")
    assert done.returncode == 0, done.stderr
    assert any("if=/dev/loop0p1 of=/dev/vdb1" in c for c in calls)
    assert any("if=/dev/loop0p2 of=/dev/vdb2" in c for c in calls)


@pytest.mark.parametrize(
    "backing, env",
    [("/run/medium-live/exfat/vdc1/tunaos.iso", {"HOST_SOURCE": "/dev/vdc1"}), ("/tunaos.iso", {}), ("/dev/dm-0", {})],
    ids=["iso-file", "iso-file-of-the-initrd", "ventoy-mapping"],
)
def test_the_disk_that_holds_the_iso_is_never_a_target(moved, backing, env):
    """A Ventoy boot: the medium is a loop device over a file on another disk."""
    tmp, run = moved
    _loop_over(tmp, backing)
    done, calls = run("/dev/vdc", **env)
    assert done.returncode == 3 and "holds the medium" in done.stderr, done.stderr
    assert writes(calls) == []
    # Another disk is still accepted.
    done, _ = run("/dev/vdb", **env)
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize(
    "target, env, message",
    [
        ("", {}, "usage"),
        ("vdb", {}, "absolute"),
        ("/dev/../etc/x", {}, "plain"),
        ("/dev/absent", {}, "not a block device"),
        ("/dev/vdb2", {}, "whole disk"),
        ("/dev/sda", {}, "medium"),
        ("/dev/vdc", {}, "not on /dev/vdc"),
        ("/dev/vdb", {"cmdline": "quiet\n"}, "not live media"),
        ("/dev/vdb", {"seed": ""}, "medium-seed-dev"),
        ("/dev/vdb", {"ROOTFS": "overlay"}, "btrfs"),
        ("/dev/vdb", {"DEVICES": "/dev/mapper/root /dev/zram0"}, "one device"),
        ("/dev/vdb", {"DEVICES": "/dev/mapper/root devid:1"}, "one device"),
        ("/dev/vdb", {"DEVICES": ""}, "one device"),
        ("/dev/vdb", {"STATS_FAIL": "1"}, "live btrfs"),
        ("/dev/vdb", {"DEVICES": "/dev/vdb3"}, "LUKS"),
        ("/dev/vdb", {"CONTAINER": "btrfs"}, "LUKS"),
        ("/dev/vdb", {"DUMP_FAIL": "1"}, "LUKS header"),
        ("/dev/vdb", {"MEDIUM_BOOT": ""}, "/boot"),
        ("/dev/vdb", {"TARGET_BOOT": ""}, "/boot"),
        ("/dev/vdb", {"TARGET_SIZE": "1999"}, "smaller"),
        ("/dev/vdb", {"MOUNTED": "/mnt"}, "mounted"),
        ("/dev/vdb", {"HOLDER": "/dev/mapper/root"}, "in use"),
        ("/dev/vdb", {"NO_VFAT": "1"}, "cannot read /dev/sda1"),
        ("/dev/vdb", {"MEDIUM_POST_FINISH": "/absent/post_finish.py"}, "/absent/post_finish.py"),
    ],
)
@pytest.mark.parametrize("dry", [[], ["--dry-run"]], ids=["real", "dry"])
def test_a_refusal_names_the_reason_and_writes_nothing(moved, dry, target, env, message):
    tmp, run = moved
    env = dict(env)
    if "cmdline" in env:
        (tmp / "cmdline").write_text(env.pop("cmdline"))
    if "seed" in env:
        env.pop("seed")
        (tmp / "run/medium-seed-dev").unlink()
    done, calls = run(*dry, target, **env)
    assert done.returncode in (2, 3) and message in done.stderr, done.stderr
    assert writes(calls) == []


def test_a_dry_run_prints_the_commands_and_runs_none(moved):
    tmp, run = moved
    done, calls = run("--dry-run", "/dev/vdb")
    assert done.returncode == 0, done.stderr
    for text in ("if=/dev/sda1 of=/dev/vdb1", "if=/dev/sda2 of=/dev/vdb2", "subvolid=5", OLD, NEW, f"--luks {LUKS}"):
        assert text in done.stdout, text
    assert writes(calls) == [] and not (tmp / "disk/boot").exists()
    assert [p.name for p in (tmp / "run").iterdir()] == ["medium-seed-dev"]


def _other_root(tmp):
    entry = tmp / "medium/boot/loader/entries/ostree-1.conf"
    entry.write_text(ENTRY.format(u="99999999-9999-4999-8999-999999999999"))


@pytest.mark.parametrize("dry", [[], ["--dry-run"]], ids=["real", "dry"])
@pytest.mark.parametrize(
    "spoil, message",
    [
        (lambda t: (t / "medium/boot/grub2").rename(t / "medium/boot/other"), "GRUB"),
        (_other_root, "no boot entry"),
        (lambda t: (t / "medium/boot/loader/entries/ostree-1.conf").unlink(), "no boot entry"),
        (lambda t: (t / "medium/esp/EFI/BOOT").rename(t / "medium/esp/EFI/other"), "EFI/BOOT"),
    ],
    ids=["no-grub", "other-root", "live-only", "no-loader"],
)
def test_a_medium_that_cannot_boot_the_target_is_refused_before_a_write(moved, dry, spoil, message):
    tmp, run = moved
    spoil(tmp)
    done, calls = run(*dry, "/dev/vdb")
    assert done.returncode == 2 and message in done.stderr, done.stderr
    assert writes(calls) == [] and not (tmp / "disk/boot").exists()
    # The mounts of the medium are gone after a refusal too.
    assert [p.name for p in (tmp / "run").iterdir()] == ["medium-seed-dev"]


def test_a_boot_partition_that_the_live_system_mounted_is_read_there(moved):
    tmp, run = moved
    done, calls = run("/dev/vdb", MEDIUM_MOUNT=str(tmp / "medium/boot"))
    assert done.returncode == 0, done.stderr
    assert not [c for c in calls if c.startswith("mount") and "/dev/sda2" in c]


def test_boot_files_that_were_not_edited_are_a_failure(moved):
    tmp, run = moved
    (tmp / "noop.py").write_text("")
    (tmp / "medium/boot/loader/entries/medium-live.conf").unlink()
    done, calls = run("/dev/vdb", MEDIUM_POST_FINISH=str(tmp / "noop.py"))
    assert done.returncode == 1 and "no boot entry" in done.stderr
    assert not [c for c in calls if c.startswith("efibootmgr")]
    # The mounts are gone after a failure too.
    assert [p.name for p in (tmp / "run").iterdir()] == ["medium-seed-dev"]


def test_a_live_entry_that_stays_is_a_failure(moved):
    tmp, run = moved
    (tmp / "noop.py").write_text("")
    done, _ = run("/dev/vdb", MEDIUM_POST_FINISH=str(tmp / "noop.py"))
    assert done.returncode == 1 and "live system" in done.stderr


def test_no_firmware_entry_is_a_warning(moved):
    _, run = moved
    done, calls = run("/dev/vdb", NO_EFIVARS="1")
    assert any(c.startswith("efibootmgr") for c in calls)
    assert done.returncode == 0 and "WARNING" in done.stderr and "EFI/BOOT" in done.stderr


def _composefs(tmp):
    """A composefs session: the karg is optional, the repository has one object."""
    (tmp / "cmdline").write_text("quiet tunaos.live composefs=?abc\n")
    entry = tmp / "medium/boot/loader/entries/ostree-1.conf"
    entry.write_text(entry.read_text().replace(" rw ", " rw composefs=?abc "))
    obj = tmp / "disk/root/composefs/objects/ab" / ("c" * 126)
    obj.parent.mkdir(parents=True)
    obj.write_text("x")


def _systemd_boot(tmp, options="rw composefs=?abc quiet"):
    """A systemd-boot composefs medium: no /boot, the entries and kernels on the ESP."""
    _composefs(tmp)
    esp = tmp / "medium/esp"
    (esp / "loader/entries").mkdir(parents=True)
    (esp / "loader/loader.conf").write_text("timeout 5\ndefault medium-live.conf\n")
    (esp / "loader/entries/bootc_marlin.conf").write_text(f"title Marlin\nlinux /EFI/Linux/abc/vmlinuz\noptions {options}\n")
    (esp / "loader/entries/medium-live.conf").write_text(
        f"title Live\nlinux /EFI/Linux/abc/vmlinuz\noptions ro composefs=?abc root=UUID={OLD} tunaos.live\n"
    )
    (esp / "EFI/Linux/medium-live").mkdir(parents=True)
    (esp / "EFI/Linux/medium-live/live.initrd").write_text("i")
    return {"MEDIUM_BOOT": "", "TARGET_BOOT": ""}


@pytest.mark.parametrize("root", ["", f" root=UUID={OLD}"], ids=["gpt-auto", "root-karg"])
def test_a_systemd_boot_medium_boots_from_the_esp_alone(moved, root):
    tmp, run = moved
    env = _systemd_boot(tmp, f"rw composefs=?abc quiet{root}")
    done, calls = run("/dev/vdb", **env)
    assert done.returncode == 0, done.stderr
    assert [c.split()[1:3] for c in calls if c.startswith("dd ")] == [["if=/dev/sda1", "of=/dev/vdb1"]]
    entries = tmp / "disk/esp/loader/entries"
    assert [p.name for p in entries.iterdir()] == ["bootc_marlin.conf"]
    options = next(x for x in (entries / "bootc_marlin.conf").read_text().splitlines() if x.startswith("options")).split()
    # No root= stays so: systemd-gpt-auto-generator finds the LUKS volume.
    want = [f"root=UUID={NEW}", f"rd.luks.uuid={LUKS}"] if root else []
    assert [a for a in options if a.startswith(("root=", "rd.luks"))] == want
    assert "composefs=abc" in options
    assert "medium-live" not in (tmp / "disk/esp/loader/loader.conf").read_text()
    assert not (tmp / "disk/esp/EFI/Linux/medium-live").exists()
    assert [c for c in calls if c.startswith("efibootmgr")]
    assert [p.name for p in (tmp / "run").iterdir()] == ["medium-seed-dev"]


@pytest.mark.parametrize("dry", [[], ["--dry-run"]], ids=["real", "dry"])
@pytest.mark.parametrize("spoil", ["live-only", "root", "mount.usr"])
def test_a_systemd_boot_medium_with_no_entry_for_this_root_is_refused(moved, dry, spoil):
    tmp, run = moved
    karg = "root" if spoil == "live-only" else spoil
    env = _systemd_boot(tmp, f"rw composefs=?abc {karg}=UUID=99999999-9999-4999-8999-999999999999")
    if spoil == "live-only":
        (tmp / "medium/esp/loader/entries/bootc_marlin.conf").unlink()
    done, calls = run(*dry, "/dev/vdb", **env)
    assert done.returncode == 2 and "no boot entry" in done.stderr, done.stderr
    assert writes(calls) == []


def _host_tools_without(tmp, name):
    """A directory of links to every tool on PATH except `name`, which a host may have."""
    host = tmp / "host"
    host.mkdir()
    for directory in os.environ["PATH"].split(os.pathsep):
        for tool in Path(directory).glob("*"):
            if tool.name != name and not (host / tool.name).is_symlink():
                (host / tool.name).symlink_to(tool.absolute())
    return host


def test_an_ostree_root_with_a_composefs_repository_is_left_alone(moved):
    """bootc unified storage fills composefs/objects, but no entry has the karg."""
    tmp, run = moved
    obj = tmp / "disk/root/composefs/objects/ab" / ("c" * 126)
    obj.parent.mkdir(parents=True)
    obj.write_text("x")
    done, calls = run("/dev/vdb")
    assert done.returncode == 0, done.stderr
    assert "no boot entry has a composefs karg, nothing to do" in done.stdout
    assert [c for c in calls if c.startswith("efibootmgr")]
    assert not [c for c in calls if c.startswith("fsverity")]


def test_the_finish_makes_composefs_verity_strict_on_the_migrated_disk(moved):
    tmp, run = moved
    _composefs(tmp)
    done, calls = run("/dev/vdb")
    assert done.returncode == 0, done.stderr
    assert any(c.startswith("fsverity enable --hash-alg=sha512 --block-size=4096 ") for c in calls), done.stdout
    text = (tmp / "disk/boot/loader/entries/ostree-1.conf").read_text()
    assert " composefs=abc " in text and "composefs=?" not in text


def test_a_composefs_session_without_a_repository_is_a_failure(moved):
    tmp, run = moved
    (tmp / "cmdline").write_text("quiet tunaos.live composefs.digest=?v1-sha512-12:abc\n")
    done, calls = run("/dev/vdb")
    assert done.returncode == 1 and "no composefs repository" in done.stderr, done.stderr
    assert not [c for c in calls if c.startswith("efibootmgr")]


def test_a_dry_run_reaches_the_verity_step_and_changes_nothing(moved):
    tmp, run = moved
    _composefs(tmp)
    done, calls = run("--dry-run", "/dev/vdb")
    assert done.returncode == 0, done.stderr
    assert "30-medium-composefs-verity /dev/vdb" in done.stdout
    assert not [c for c in calls if c.startswith("fsverity")]


@pytest.mark.parametrize("dry", [[], ["--dry-run"]], ids=["real", "dry"])
@pytest.mark.parametrize("missing", ["hook", "fsverity"])
def test_a_missing_verity_tool_is_refused_before_a_write(moved, dry, missing):
    tmp, run = moved
    _composefs(tmp)
    env = {"MEDIUM_VERITY_HOOK": "/absent/hook"}
    if missing == "fsverity":
        (tmp / "bin/fsverity").unlink()
        env = {"PATH": f"{tmp / 'bin'}:{_host_tools_without(tmp, 'fsverity')}"}
    done, calls = run(*dry, "/dev/vdb", **env)
    message = "/absent/hook" if missing == "hook" else "no fsverity"
    assert done.returncode == 2 and message in done.stderr, done.stderr
    assert writes(calls) == []


def test_the_live_layer_installs_the_script_executable():
    layer = (MEDIUM / "Containerfile.live").read_text()
    path = "/usr/libexec/medium-migrate-finish"
    assert f"COPY hooks/medium-migrate-finish {path}" in layer
    assert path in layer.split("chmod 0755", 1)[1].split(";", 1)[0]
