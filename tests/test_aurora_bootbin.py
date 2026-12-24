"""Run Aurora's real updater, with our ostree front, on a scratch root and ESP.

ADR 0020, "boot.bin on bootc". Aurora's package is not in this repository:
scripts/fetch-aurora-updater.sh unpacks it and AURORA_UPDATER names the
directory. .github/workflows/aurora-trial.yml does both. Without it these tests
are skipped.

What no test here can show: that a Mac boots the file, the trial boot in aura,
and the mount of the real ESP.
"""
import importlib.util
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
FRONT = REPO / "build_scripts/asahi/aurora-bootbin/aurora_bootbin.py"
INSTALL = REPO / "build_scripts/asahi/install-aurora-bootbin.sh"
PACKAGES = os.environ.get("AURORA_UPDATER")

pytestmark = pytest.mark.skipif(
    not PACKAGES, reason="AURORA_UPDATER is not set; see scripts/fetch-aurora-updater.sh"
)

TARGET = "esp/m1n1/boot.bin"
KERNEL_OLD = "7.3.0-93.fc45.aurora.aarch64"
KERNEL_NEW = "7.3.0-94.fc45.aurora.aarch64"
ROLLBACK, BOOTED = "a" * 64 + ".0", "b" * 64 + ".0"


def block_device():
    for path in sorted(Path("/dev").iterdir()):
        try:
            if stat.S_ISBLK(path.stat().st_mode):
                return str(path)
        except OSError:
            continue
    return "/dev/no-block-device"


def dtb(marker):
    source = (
        '/dts-v1/; / { compatible = "apple,j313", "apple,t8103", "apple,arm-platform"; '
        f'model = "{marker}"; }};'
    )
    return subprocess.run(
        ["dtc", "-I", "dts", "-O", "dtb"], input=source.encode(), capture_output=True, check=True
    ).stdout


def aura(version):
    return f"AURA##aura_ver##{version}\0".encode()


class Mac:
    """A scratch root: two ostree deployments, the booted /usr and an ESP."""

    def __init__(self, root, family):
        self.root = root.resolve()
        self.libexec = Path(PACKAGES).resolve() / family / "usr/libexec/aurora"
        self.write("run/ostree-booted", b"")
        self.write("proc/device-tree/compatible", b"apple,j313\0apple,t8103\0apple,arm-platform\0")
        self.deploy(ROLLBACK, KERNEL_OLD, "trees-old")
        self.deploy(BOOTED, KERNEL_NEW, "trees-new")
        self.boot(BOOTED)
        self.boot_chain("1.0.0b22")
        self.write(TARGET, aura("1.0.0b21") + b"previous Stage 2")
        # What ostree writes. Aurora reads `version` as a kernel release.
        for index, name in enumerate((ROLLBACK, BOOTED), start=1):
            self.write(f"boot/loader/entries/ostree-{index}.conf",
                       f"version {index}\nlinux /boot/ostree/default-{name[:8]}/vmlinuz\n".encode())
        self.env = {
            "TARGET": "/" + TARGET, "ESP_ROOT": "/esp", "ESP_DEVICE": block_device(),
            "ESP_FSTYPE": "vfat", "AURORA_KERNEL_ACTION": "refresh",
        }

    def write(self, relative, data):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def read(self, relative=TARGET):
        return (self.root / relative).read_bytes()

    def deployment(self, name):
        return self.root / "sysroot/ostree/deploy/default/deploy" / name

    def deploy(self, name, kernel, marker):
        modules = f"sysroot/ostree/deploy/default/deploy/{name}/usr/lib/modules/{kernel}"
        self.write(f"{modules}/vmlinuz", b"kernel " + kernel.encode())
        self.write(f"{modules}/dtb/apple/t8103-j313.dtb", dtb(marker))

    def boot(self, name):
        boot_checksum = name[:4]
        link = self.root / "sysroot/ostree/boot.1/default" / boot_checksum / "0"
        link.parent.mkdir(parents=True, exist_ok=True)
        if not link.is_symlink():
            link.symlink_to(f"../../../deploy/default/deploy/{name}")
        self.write("proc/cmdline", f"root=UUID=x rw ostree=/ostree/boot.1/default/{boot_checksum}/0\n".encode())

    def boot_chain(self, version):
        """The aura and U-Boot of the booted /usr."""
        self.write("usr/lib/aurora-boot/aura.bin", aura(version))
        self.write("usr/lib/aurora-boot/u-boot-nodtb.bin", b"u-boot " + version.encode())

    def run(self, capsys, *argv):
        spec = importlib.util.spec_from_file_location("aurora_bootbin", FRONT)
        module = importlib.util.module_from_spec(spec)
        previous = os.environ.get("AURORA_BOOTCHAIN_DIR")
        os.environ["AURORA_BOOTCHAIN_DIR"] = str(self.libexec)
        try:
            spec.loader.exec_module(module)
            code = module.main(list(argv), root=self.root, env=dict(self.env))
        finally:
            if previous is None:
                os.environ.pop("AURORA_BOOTCHAIN_DIR")
            else:
                os.environ["AURORA_BOOTCHAIN_DIR"] = previous
        captured = capsys.readouterr()
        return code, captured.out + captured.err

    def leftovers(self):
        return sorted(p.name for p in (self.root / "esp/m1n1").iterdir()
                      if p.name not in ("boot.bin", "boot.bin.old"))


@pytest.fixture(params=["fedora", "debian"])
def mac(request, tmp_path):
    return Mac(tmp_path / "root", request.param)


def assert_refused(mac, capsys, *argv):
    before = mac.read() if (mac.root / TARGET).is_file() else None
    code, output = mac.run(capsys, *argv)
    assert code != 0, output
    if before is not None:
        assert mac.read() == before
    assert mac.leftovers() == []
    return output


def test_aurora_alone_refuses_an_ostree_system(mac, capsys):
    """The gap this closes. If this fails, Aurora reads ostree and our front can go."""
    (mac.root / "run/ostree-booted").unlink()
    assert_refused(mac, capsys)


def test_boot_bin_follows_the_booted_deployment(mac, capsys):
    previous = mac.read()
    code, output = mac.run(capsys)
    assert code == 0, output
    written = mac.read()
    assert dtb("trees-new") in written and dtb("trees-old") not in written
    assert written.startswith(aura("1.0.0b22"))
    assert mac.read(TARGET + ".old") == previous
    assert mac.leftovers() == []
    # /boot is read-only on ostree, so nothing of the run may land there.
    assert sorted(p.name for p in (mac.root / "boot").iterdir()) == ["loader"]
    assert mac.run(capsys)[0] == 0
    assert mac.read() == written
    assert mac.read(TARGET + ".old") == previous


def test_rollback_takes_the_trees_of_the_rolled_back_deployment(mac, capsys):
    assert mac.run(capsys)[0] == 0
    mac.boot(ROLLBACK)
    code, output = mac.run(capsys)
    assert code == 0, output
    assert dtb("trees-old") in mac.read()


def test_rollback_to_an_older_aura_keeps_the_newer_boot_bin(mac, capsys):
    assert mac.run(capsys)[0] == 0
    written = mac.read()
    # After the reboot the newer Stage 2 runs, under the older deployment.
    mac.write("proc/device-tree/chosen/aurora,aura-stage2-version", b"1.0.0b22\0")
    mac.boot(ROLLBACK)
    mac.boot_chain("1.0.0b20")
    code, output = mac.run(capsys)
    assert code == 0, output
    assert mac.read() == written
    assert "older than the running Stage 2" in output


@pytest.mark.parametrize("newer", [BOOTED, ROLLBACK])
def test_different_dt_abi_generations_keep_stage2(mac, capsys, newer):
    kernel = KERNEL_NEW if newer == BOOTED else KERNEL_OLD
    (mac.deployment(newer) / f"usr/lib/modules/{kernel}/dtb-abi").write_text("2\n")
    assert "generation 2" in assert_refused(mac, capsys)


def test_a_staged_deployment_is_checked_too(mac, capsys):
    mac.deploy("c" * 64 + ".0", "7.4.0-1.fc45.aurora.aarch64", "trees-staged")
    modules = mac.deployment("c" * 64 + ".0") / "usr/lib/modules/7.4.0-1.fc45.aurora.aarch64"
    (modules / "dtb-abi").write_text("2\n")
    assert_refused(mac, capsys)


def test_two_deployments_with_one_kernel_release_are_both_checked(mac, capsys):
    shutil.rmtree(mac.deployment(ROLLBACK))
    mac.deploy(ROLLBACK, KERNEL_NEW, "trees-other")
    assert mac.run(capsys)[0] == 0
    assert dtb("trees-new") in mac.read() and dtb("trees-other") not in mac.read()


def test_an_asahi_boot_bin_is_not_converted(mac, capsys):
    mac.write(TARGET, b"m1n1##m1n1_ver##v1.4.21\0 and Asahi trees")
    assert "Asahi" in assert_refused(mac, capsys)
    # The override is for versions, not for this.
    assert_refused(mac, capsys, "--allow-downgrade")


def test_no_boot_bin_is_never_created(mac, capsys):
    (mac.root / TARGET).unlink()
    assert_refused(mac, capsys)
    assert not (mac.root / TARGET).exists()


def break_asahi_rollback(mac):
    shutil.rmtree(mac.deployment(ROLLBACK))
    mac.deploy(ROLLBACK, "6.19.0-asahi+16k", "trees-asahi")


def break_no_kernel(mac):
    (mac.deployment(ROLLBACK) / f"usr/lib/modules/{KERNEL_OLD}/vmlinuz").unlink()


def break_no_dtbs(mac):
    shutil.rmtree(mac.deployment(ROLLBACK) / f"usr/lib/modules/{KERNEL_OLD}/dtb")


def break_corrupt_dtb(mac):
    (mac.deployment(BOOTED) / f"usr/lib/modules/{KERNEL_NEW}/dtb/apple/t8103-j313.dtb").write_bytes(b"junk")


def break_booted_unknown(mac):
    mac.write("proc/cmdline", b"root=UUID=x ostree=/ostree/boot.1/default/gone/0\n")


def break_empty_uboot(mac):
    mac.write("usr/lib/aurora-boot/u-boot-nodtb.bin", b"")
    mac.env["U_BOOT"] = "/usr/lib/aurora-boot/u-boot-nodtb.bin"


def break_unversioned_aura(mac):
    mac.write("usr/lib/aurora-boot/aura.bin", b"not aura")


@pytest.mark.parametrize("breakage", [
    break_asahi_rollback, break_no_kernel, break_no_dtbs, break_corrupt_dtb,
    break_booted_unknown, break_empty_uboot, break_unversioned_aura,
])
def test_what_cannot_be_verified_changes_nothing(mac, capsys, breakage):
    breakage(mac)
    assert_refused(mac, capsys)


def test_composefs_without_ostree_is_refused(mac, capsys):
    (mac.root / "run/ostree-booted").unlink()
    mac.write("proc/cmdline", b"composefs=abc rw\n")
    assert_refused(mac, capsys)


def test_a_failed_write_leaves_the_working_file(mac, capsys, monkeypatch):
    real = os.replace

    def full(source, destination, *args, **kwargs):
        if str(destination) == str(mac.root / TARGET):
            raise OSError(28, "No space left on device")
        return real(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", full)
    assert_refused(mac, capsys)


def test_trial_is_staged_and_then_committed(mac, capsys, tmp_path, monkeypatch):
    """A Stage 1 from aura 1.0.0b4 on tries a new Stage 2 once before it replaces the old one."""
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in {
        "findmnt": f'echo "$@" >>"{tmp_path}/findmnt.log"; echo /dev/nvme0n1p5',
        "lsblk": "echo nvme0n1p5",
        "blockdev": "exit 0",
    }.items():
        stub = stubs / name
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stubs}:{os.environ['PATH']}")
    if not Path(mac.env["ESP_DEVICE"]).exists():
        pytest.skip("aura-try needs a block device node to name as the ESP")
    mac.write("proc/device-tree/chosen/aura,stage1-version", b"1.0.0b8\0")
    mac.write("sys/kernel/debug/devices_deferred", b"")
    previous = mac.read()

    code, output = mac.run(capsys)
    assert code == 0, output
    assert mac.read() == previous
    assert mac.read("esp/aura-try") == b"armed\nm1n1/boot.bin.next\n"
    candidate = mac.read(TARGET + ".next")
    assert dtb("trees-new") in candidate

    # aura spends the marker and starts the candidate.
    mac.write("esp/aura-try", b"spent\nm1n1/boot.bin.next\n")
    mac.write("proc/device-tree/chosen/aurora,trial", b"m1n1/boot.bin.next\0")
    code, output = mac.run(capsys, "--commit")
    assert code == 0, output
    assert mac.read() == candidate
    assert mac.read(TARGET + ".prev") == previous
    assert not (mac.root / "esp/aura-try").exists()
    assert "/sysroot" in (tmp_path / "findmnt.log").read_text()


@pytest.mark.parametrize("family, config", [
    ("fedora", "etc/sysconfig/update-aura"),
    ("debian", "etc/default/update-aura"),
])
def test_the_packaged_command_uses_the_front(tmp_path, capsys, family, config):
    """install-aurora-bootbin.sh on the real package, then the real update-aura."""
    mac = Mac(tmp_path / "root", family)
    image = tmp_path / "image"
    shutil.copytree(Path(PACKAGES) / family, image, symlinks=True)
    command = image / "usr/bin/update-aura"
    for _ in range(2):
        subprocess.run(["bash", str(INSTALL)], env={**os.environ, "DESTDIR": str(image)}, check=True)
    assert (image / config).read_text().count("aurora-bootbin") == 1
    drop_in = image / "usr/lib/systemd/system/aurora-stage2-commit.service.d/50-tunaos-bootbin.conf"
    assert "ExecStartPost=/usr/libexec/tunaos/aurora-bootbin/refresh" in drop_in.read_text()

    # Point the system paths at the image, and give the front the scratch root.
    lib = image / "usr/libexec/tunaos/aurora-bootbin"
    for path in (command, image / config, lib / "python3"):
        if path.is_file():
            text = path.read_text()
            for system in ("/usr/libexec/tunaos", "/etc/sysconfig/", "/etc/default/", "/run/lock"):
                text = text.replace(system, f"{image}{system}")
            path.write_text(text)
    (lib / "aurora_bootbin.py").rename(lib / "real.py")
    (lib / "aurora_bootbin.py").write_text(
        "import importlib.util, pathlib, sys\n"
        f"spec = importlib.util.spec_from_file_location('front', {str(lib / 'real.py')!r})\n"
        "front = importlib.util.module_from_spec(spec); spec.loader.exec_module(front)\n"
        f"sys.exit(front.main(root=pathlib.Path({str(mac.root)!r})))\n"
    )
    stubs = tmp_path / "bin"
    stubs.mkdir()
    (stubs / "findmnt").write_text(
        f'#!/bin/sh\ncase "$2" in TARGET) echo /esp ;; SOURCE) echo {mac.env["ESP_DEVICE"]} ;; *) echo vfat ;; esac\n'
    )
    (stubs / "findmnt").chmod(0o755)
    env = {
        "PATH": f"{stubs}:{os.environ['PATH']}", "TARGET": "/" + TARGET,
        "AURORA_BOOTCHAIN_DIR": str(mac.libexec),
        "M1N1": "/usr/lib/aurora-boot/aura.bin", "AURA": "/usr/lib/aurora-boot/aura.bin",
        "U_BOOT": "/usr/lib/aurora-boot/u-boot-nodtb.bin", "CONFIG": "/etc/aura.conf",
    }
    run = subprocess.run(["bash", str(command)], env=env, capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
    assert dtb("trees-new") in mac.read()
