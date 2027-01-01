"""medium-live-undo: a system that moved to the disk keeps no live session (tunaOS#4908).

/etc, /run and /var are trees in tmp_path, and userdel is a fake that edits
passwd and shadow. The btrfs_migrate lane proves the real first start.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

MEDIUM = Path(__file__).resolve().parents[1] / "installer-medium"
UNITS = MEDIUM / "live/usr/lib/systemd/system"
UNDO = MEDIUM / "live/usr/libexec/medium-live-undo"
SETUP = MEDIUM / "live/usr/libexec/medium-live-setup"

# Only root can give files to another account: others give them to themselves.
JO = os.getuid() or 1001

USERDEL = """#!/bin/sh
echo "$*" >>"$T/userdel"
[ ! -e "$T/userdel-fails" ] || exit 8
sed -i /^liveuser:/d "$MEDIUM_LIVE_ROOT/etc/passwd" "$MEDIUM_LIVE_ROOT/etc/shadow"
"""


class Disk:
    def __init__(self, tmp):
        self.tmp, self.root = tmp, tmp / "root"
        (tmp / "bin").mkdir()
        (tmp / "bin/userdel").write_text(USERDEL)
        (tmp / "bin/userdel").chmod(0o755)
        self.write("etc/passwd", "root:x:0:0::/root:/bin/sh\n")
        self.write("etc/shadow", "root:*::\n")
        self.write("etc/gdm/custom.conf", "[daemon]\n# of the image\n")
        self.write("etc/locale.conf", "LANG=C.UTF-8\n")
        self.write("etc/untouched", "x\n")
        (self.root / "etc/systemd/system").mkdir(parents=True)
        (self.root / "etc/systemd/system/display-manager.service").symlink_to("/usr/lib/gdm.service")

    def write(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        return file

    def add(self, path, text):
        self.write(path, (self.root / path).read_text() + text)

    def read(self, path):
        return (self.root / path).read_text()

    def undo(self, action):
        return subprocess.run(
            [str(UNDO), action], capture_output=True, text=True, check=False, timeout=60,
            env={**os.environ, "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}", "T": str(self.tmp),
                 "MEDIUM_LIVE_ROOT": str(self.root)},
        )

    def live_setup(self):
        """What medium-live-setup and a per-desktop hook of it do."""
        assert self.undo("snapshot").returncode == 0
        self.add("etc/passwd", "liveuser:x:1000:1000::/var/home/liveuser:/bin/bash\n")
        self.add("etc/shadow", "liveuser:::\n")
        self.write("etc/sudoers.d/medium-live", "liveuser ALL=(ALL) NOPASSWD: ALL\n")
        self.write("etc/gdm/custom.conf", "[daemon]\nAutomaticLogin = liveuser\n")
        self.write("etc/xdg/kscreenlockerrc", "[Daemon]\nAutolock=false\n")
        self.write("etc/locale.conf", "LANG=en_US.UTF-8\n")
        link = self.root / "etc/systemd/system/display-manager.service"
        link.unlink()
        link.symlink_to("/usr/lib/other.service")
        self.write("var/lib/AccountsService/users/liveuser", "[User]\n")
        self.write("var/home/liveuser/Desktop/Install.desktop", "[Desktop Entry]\n")
        self.write("var/home/liveuser/.config/settings", "x\n")
        self.write("var/lib/extensions/medium-tools.raw", "x")
        self.write("var/lib/extensions/mine.raw", "x")
        done = self.undo("record")
        assert done.returncode == 0, done.stderr

    def new_user(self):
        self.add("etc/passwd", f"jo:x:{JO}:{os.getgid()}::/home/jo:/bin/bash\n")
        (self.root / "home/jo").mkdir(parents=True)


@pytest.fixture
def disk(tmp_path):
    return Disk(tmp_path)


def test_the_first_start_removes_the_live_session(disk):
    disk.live_setup()
    done = disk.undo("run")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "/etc/sudoers.d/medium-live: removed" in done.stdout
    assert "liveuser" not in disk.read("etc/passwd") + disk.read("etc/shadow")
    assert disk.read("etc/gdm/custom.conf") == "[daemon]\n# of the image\n"
    assert os.readlink(disk.root / "etc/systemd/system/display-manager.service") == "/usr/lib/gdm.service"
    for gone in (
        "etc/sudoers.d/medium-live", "etc/xdg/kscreenlockerrc", "var/lib/AccountsService/users/liveuser",
        "var/home/liveuser", "var/lib/extensions/medium-tools.raw", "var/lib/medium-live/undo",
    ):
        assert not (disk.root / gone).exists(), gone
    assert (disk.root / "var/lib/extensions/mine.raw").exists()
    assert disk.read("etc/untouched") == "x\n"


def test_what_the_install_chose_stays(disk):
    """The language can equal the live one, and the automatic login can be that
    of the new account, in the very file that the live setup wrote."""
    disk.live_setup()
    disk.write("etc/gdm/custom.conf", "[daemon]\nAutomaticLogin = jo\n")
    assert disk.undo("run").returncode == 0
    assert disk.read("etc/locale.conf") == "LANG=en_US.UTF-8\n"
    assert "jo" in disk.read("etc/gdm/custom.conf")


def test_a_changed_file_that_still_names_the_live_user_goes_back(disk):
    disk.live_setup()
    disk.write("etc/gdm/custom.conf", "[daemon]\nTimedLogin = x\nAutomaticLogin = liveuser\n")
    assert disk.undo("run").returncode == 0
    assert disk.read("etc/gdm/custom.conf") == "[daemon]\n# of the image\n"


def test_cups_subscriptions_written_after_the_record_are_removed(disk):
    """cupsd writes them during the live session, so the record does not list them."""
    disk.live_setup()
    names = ("etc/cups/subscriptions.conf", "etc/cups/subscriptions.conf.O")
    for name in names:
        disk.write(name, "<Subscription 1>\nOwner liveuser\n</Subscription>\n")
    done = disk.undo("run")
    assert done.returncode == 0, done.stdout + done.stderr
    for name in names:
        assert not (disk.root / name).exists(), name


def test_cups_subscriptions_of_others_stay(disk):
    disk.live_setup()
    text = "<Subscription 1>\nOwner jo\n</Subscription>\n"
    disk.write("etc/cups/subscriptions.conf", text)
    assert disk.undo("run").returncode == 0
    assert disk.read("etc/cups/subscriptions.conf") == text


def test_files_saved_in_the_live_session_go_to_the_new_account(disk):
    disk.live_setup()
    disk.new_user()
    disk.write("var/home/liveuser/Documents/letter.txt", "hello")
    (disk.root / "var/home/liveuser/Music").mkdir()
    (disk.root / "var/home/liveuser/link").symlink_to("/etc/shadow")
    before = (disk.root / "etc/shadow").stat().st_uid
    done = disk.undo("run")
    assert done.returncode == 0, done.stderr
    saved = disk.root / "home/jo/Live session"
    assert (saved / "Documents/letter.txt").read_text() == "hello"
    assert (saved / "Documents/letter.txt").stat().st_uid == JO
    # Not the empty folders, nor what the live setup put there.
    assert sorted(p.name for p in saved.iterdir()) == ["Documents", "link"]
    assert (disk.root / "etc/shadow").stat().st_uid == before


def test_files_saved_live_are_kept_when_nobody_has_an_account_yet(disk):
    disk.live_setup()
    disk.write("var/home/liveuser/letter.txt", "hello")
    assert disk.undo("run").returncode == 0
    assert disk.read("var/lib/medium-live/Live session/letter.txt") == "hello"


def test_logins_stay_off_while_the_live_account_is_there(disk):
    disk.live_setup()
    (disk.tmp / "userdel-fails").touch()
    done = disk.undo("run")
    assert done.returncode == 1 and "still in /etc/passwd" in done.stdout
    # The rule with no password is gone even so, and the next start tries again.
    assert not (disk.root / "etc/sudoers.d/medium-live").exists()
    assert (disk.root / "var/lib/medium-live/undo").exists()
    (disk.tmp / "userdel-fails").unlink()
    assert disk.undo("run").returncode == 0


def test_a_start_that_was_cut_short_is_finished_by_the_next(disk):
    disk.live_setup()
    (disk.root / "var/lib/medium-live/undo/changed.json").unlink()
    assert disk.undo("run").returncode == 0
    assert "liveuser" not in disk.read("etc/passwd")


def test_the_setup_can_run_twice(disk):
    disk.live_setup()
    assert disk.undo("snapshot").returncode == 0
    assert disk.undo("record").returncode == 0
    assert disk.undo("run").returncode == 0
    assert disk.read("etc/gdm/custom.conf") == "[daemon]\n# of the image\n"


def test_the_record_is_private(disk):
    disk.live_setup()
    assert (disk.root / "var/lib/medium-live/undo").stat().st_mode & 0o777 == 0o700


def test_the_setup_records_only_on_a_seed_medium():
    text = SETUP.read_text()
    snapshot, record = '[[ "${seed}" = 0 ]] || /usr/libexec/medium-live-undo snapshot', "medium-live-undo record"
    assert text.index("/run/medium-seed-zram") < text.index(snapshot) < text.index("useradd --create-home")
    assert text.index("live-setup.d/*") < text.rindex(record)


def test_no_login_before_the_live_account_is_gone():
    unit = (UNITS / "medium-live-undo.service").read_text()
    assert "ConditionKernelCommandLine=!tunaos.live" in unit
    assert "ConditionPathExists=/var/lib/medium-live/undo" in unit
    assert re.search(r"^Before=.*systemd-user-sessions\.service", unit, re.MULTILINE)
    layer = (MEDIUM / "Containerfile.live").read_text()
    assert "medium-live-undo.service:sysinit.target" in layer
    assert "systemd-user-sessions.service.requires/medium-live-undo.service" in layer
