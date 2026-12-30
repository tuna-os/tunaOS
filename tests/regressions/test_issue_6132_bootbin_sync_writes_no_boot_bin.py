"""tunaOS#6132: asahi-bootbin-sync never refreshed <ESP>/m1n1/boot.bin.

Three causes, each enough on its own. The script passed the directory
<ESP>/m1n1 to update-m1n1, whose first argument is the output file (ADR 0020
run: "sha512sum: .../esp/m1n1: Is a directory", rc=1). The Fedora 20250713-7
and Hyperscale 20250426.1 /etc/sysconfig/update-m1n1 set DTBS under /boot/dtb,
which the image does not supply. The unit's ConditionKernelVersion=asahi is a
whole-string glob (systemd condition.c), so no kernel release matched it.

Falsification: behavioural for the first two — run the sync script against a
scratch root with an update-m1n1 that keeps the packaged argument and config
contract; structural for the unit — restore the ConditionKernelVersion line.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ASAHI = ROOT / "build_scripts/asahi"

# The lines of update-m1n1 (asahi-scripts b6f72e6c) that decide what is read and
# written. @CONFIG@ is /etc/sysconfig (Fedora, EL10, openSUSE) or /etc/default.
UPDATE_M1N1 = """#!/bin/sh
set -e
[ -e "@CONFIG@" ] && . "@CONFIG@"
[ -n "$M1N1_UPDATE_DISABLED" ] && exit 0
: ${TARGET:="$1"}
[ -n "$DTBS" ] || : ${DTBS:="/nonexistent/*.dtb"}
cat "$M1N1" $DTBS >"${TARGET}.new"
cat "$U_BOOT" >>"${TARGET}.new"
if [ -e "$TARGET" ]; then
    SHA512_CUR=$(sha512sum "$TARGET" | cut -d' ' -f1)
    SHA512_NEW=$(sha512sum "$TARGET.new" | cut -d' ' -f1)
    [ "$SHA512_CUR" != "$SHA512_NEW" ] && cp -f "$TARGET" "${TARGET}.old"
fi
mv -f "${TARGET}.new" "$TARGET"
"""

# What the packaged config sets, by family. `{root}/boot/dtb` does not exist.
CONFIGS = {
    "fedora": ("etc/sysconfig", 'DTBS="{root}/boot/dtb"\n'),
    "el10": (
        "etc/sysconfig",
        'DTBS="{root}/boot/dtb/apple/t6*.dtb {root}/boot/dtb/apple/t81*.dtb"\n',
    ),
    "opensuse": ("etc/sysconfig", "DTBS={root}/boot/dtb/apple/*\n"),
    "arch-debian": ("etc/default", None),
}


class Machine:
    def __init__(self, tmp_path: Path, family: str):
        self.root = tmp_path / "root"
        directory, config = CONFIGS[family]
        self.config = self.root / directory / "update-m1n1"
        self.write("proc/device-tree/compatible", "apple,j313\0apple,arm-platform\0")
        self.write("usr/lib/asahi-boot/m1n1.bin", "M1N1.")
        self.write("usr/lib/asahi-boot/u-boot-nodtb.bin", "UBOOT.")
        self.write("usr/lib/modules/6.16.0+16k/dtb/apple/t8103-j313.dtb", "NEW-T8103.")
        self.write("usr/lib/modules/6.16.0+16k/dtb/apple/t6000-j314s.dtb", "NEW-T6000.")
        self.boot_bin = self.write("boot/efi/m1n1/boot.bin", "OLD")
        self.backup = self.boot_bin.with_name("boot.bin.bak")
        self.stamp = self.boot_bin.with_name(".bootbin.sha256")
        if config is not None:
            self.write(f"{directory}/update-m1n1", config.format(root=self.root))

        # The image build's own step, on the packaged config.
        subprocess.run(
            ["bash", str(ASAHI / "install-bootbin-sync.sh")],
            check=True,
            env={**os.environ, "DEST": str(self.root)},
            capture_output=True,
        )

        stub = self.write("bin/update-m1n1", UPDATE_M1N1.replace("@CONFIG@", str(self.config)))
        stub.chmod(0o755)

    def write(self, path: str, text: str) -> Path:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        return target

    def sync(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(self.root / "usr/libexec/asahi-bootbin-sync")],
            capture_output=True,
            text=True,
            check=False,
            env={
                "PATH": f"{self.root}/bin:{os.environ['PATH']}",
                "BOOTBIN_SYNC_ROOT": str(self.root),
                "M1N1": str(self.root / "usr/lib/asahi-boot/m1n1.bin"),
                "U_BOOT": str(self.root / "usr/lib/asahi-boot/u-boot-nodtb.bin"),
            },
        )


@pytest.mark.parametrize("family", CONFIGS)
def test_boot_bin_is_rebuilt_from_the_deployed_device_trees(tmp_path, family):
    machine = Machine(tmp_path, family)
    result = machine.sync()
    assert result.returncode == 0, result.stdout + result.stderr
    assert machine.boot_bin.read_text() == "M1N1.NEW-T6000.NEW-T8103.UBOOT."
    assert machine.backup.read_text() == "OLD"
    assert len(machine.stamp.read_text().strip()) == 64


def test_an_up_to_date_esp_is_left_alone(tmp_path):
    machine = Machine(tmp_path, "fedora")
    assert machine.sync().returncode == 0
    machine.boot_bin.write_text("UNTOUCHED")
    assert machine.sync().returncode == 0
    assert machine.boot_bin.read_text() == "UNTOUCHED"


def files(machine) -> list[str]:
    return sorted(p.name for p in machine.boot_bin.parent.iterdir())


def log_calls(machine, *names) -> Path:
    """Wrap commands so that each call is recorded, with the stamp's presence."""
    log = machine.root / "calls.log"
    for name in names:
        real = shutil.which(name)
        machine.write(
            f"bin/{name}",
            f'#!/bin/sh\ns=no; [ -e "{machine.stamp}" ] && s=yes\n'
            f'echo "{name} $* stamp=$s" >>"{log}"\nexec {real} "$@"\n',
        ).chmod(0o755)
    return log


def test_a_failed_update_restores_the_old_boot_bin_and_flushes_it_first(tmp_path):
    machine = Machine(tmp_path, "fedora")
    # Damage the target, leave a partial .new, then fail.
    machine.write("bin/update-m1n1", '#!/bin/sh\nprintf SHORT >"$1"\nprintf P >"$1.new"\nexit 1\n')
    log = log_calls(machine, "sync", "mv")
    result = machine.sync()
    assert result.returncode == 1, result.stdout + result.stderr
    assert machine.boot_bin.read_text() == "OLD"
    assert not machine.stamp.exists()
    assert files(machine) == ["boot.bin", "boot.bin.bak"]
    calls = [line.rsplit(" ", 1)[0] for line in log.read_text().splitlines()]
    restore = f"{machine.boot_bin}.tmp"
    rename = calls.index(f"mv -f {restore} {machine.boot_bin}")
    assert f"sync {restore}" in calls[:rename]
    assert f"sync -f {machine.root}/boot/efi" in calls[rename:]


def test_a_failed_update_does_not_rewrite_an_intact_boot_bin(tmp_path):
    machine = Machine(tmp_path, "fedora")
    machine.write("bin/update-m1n1", "#!/bin/sh\nexit 1\n")
    inode = machine.boot_bin.stat().st_ino
    assert machine.sync().returncode == 1
    assert machine.boot_bin.stat().st_ino == inode
    assert not machine.stamp.exists()


def test_a_failed_backup_keeps_the_old_backup_and_boot_bin(tmp_path):
    machine = Machine(tmp_path, "fedora")
    machine.backup.write_text("OLDER")
    # A full ESP: the copy writes part of the file, then fails.
    machine.write("bin/cp", '#!/bin/sh\nfor last; do :; done\nprintf O >"$last"\nexit 1\n').chmod(
        0o755
    )
    result = machine.sync()
    assert result.returncode == 1
    assert "back up" in result.stderr
    assert machine.backup.read_text() == "OLDER"
    assert machine.boot_bin.read_text() == "OLD"
    assert files(machine) == ["boot.bin", "boot.bin.bak"]


def test_boot_bin_is_flushed_before_the_stamp_is_written(tmp_path):
    machine = Machine(tmp_path, "fedora")
    log = log_calls(machine, "sync")
    assert machine.sync().returncode == 0
    assert f"sync -f {machine.root}/boot/efi stamp=no" in log.read_text().splitlines()


@pytest.mark.parametrize("setting", ["M1N1_UPDATE_DISABLED=1", "TARGET=/elsewhere/boot.bin"])
@pytest.mark.parametrize("family", CONFIGS)
def test_a_config_that_stops_the_write_is_not_stamped(tmp_path, family, setting):
    machine = Machine(tmp_path, family)
    machine.config.parent.mkdir(parents=True, exist_ok=True)
    with machine.config.open("a") as config:
        config.write(f"{setting}\n")
    result = machine.sync()
    assert result.returncode == 0, result.stdout + result.stderr
    assert setting.split("=")[0] in result.stdout
    assert files(machine) == ["boot.bin"]
    assert machine.boot_bin.read_text() == "OLD"


@pytest.mark.parametrize("updater", ["exit 0", 'printf OTHER >"$1"'])
def test_an_update_that_did_not_build_boot_bin_is_not_stamped(tmp_path, updater):
    machine = Machine(tmp_path, "fedora")
    machine.write("bin/update-m1n1", f"#!/bin/sh\n{updater}\n")
    result = machine.sync()
    assert result.returncode == 1
    assert "did not" in result.stderr
    assert machine.boot_bin.read_text() == "OLD"
    assert not machine.stamp.exists()


@pytest.mark.parametrize("left", [[], ["t8015-d22.dtb"]])
def test_missing_device_trees_are_reported_and_nothing_is_written(tmp_path, left):
    machine = Machine(tmp_path, "fedora")
    dtbs = machine.root / "usr/lib/modules/6.16.0+16k/dtb/apple"
    for dtb in dtbs.iterdir():
        dtb.unlink()
    for name in left:
        (dtbs / name).write_text("PHONE.")
    result = machine.sync()
    assert result.returncode == 1
    assert str(dtbs) in result.stderr
    assert files(machine) == ["boot.bin"]
    assert machine.boot_bin.read_text() == "OLD"


def test_one_device_tree_family_is_enough(tmp_path):
    machine = Machine(tmp_path, "fedora")
    (machine.root / "usr/lib/modules/6.16.0+16k/dtb/apple/t6000-j314s.dtb").unlink()
    result = machine.sync()
    assert result.returncode == 0, result.stdout + result.stderr
    assert machine.boot_bin.read_text() == "M1N1.NEW-T8103.UBOOT."


def test_other_hardware_is_not_touched(tmp_path):
    machine = Machine(tmp_path, "fedora")
    machine.write("proc/device-tree/compatible", "qcom,x1e80100\0")
    assert machine.sync().returncode == 0
    assert machine.boot_bin.read_text() == "OLD"
    assert not machine.backup.exists()


def test_the_image_gets_the_vendored_pair_and_the_unit_can_start(tmp_path):
    machine = Machine(tmp_path, "fedora")
    units = machine.root / "usr/lib/systemd/system"
    unit = (units / "asahi-bootbin-sync.service").read_text()
    assert "ExecStart=/usr/libexec/asahi-bootbin-sync" in unit
    assert not [line for line in unit.splitlines() if line.startswith("ConditionKernelVersion=")]
    assert (units / "multi-user.target.wants/asahi-bootbin-sync.service").resolve().is_file()
    assert "curl" not in (ASAHI / "install-bootbin-sync.sh").read_text()
