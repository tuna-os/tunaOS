"""Run Aurora's real updater, with our ostree front, on a scratch root and ESP.

ADR 0020, "boot.bin on bootc". Aurora's package is not in this repository:
scripts/fetch-aurora-updater.sh unpacks it and AURORA_UPDATER names the
directory, so this file is not named test_*.py: the default pytest run does not
collect it. .github/workflows/aurora-trial.yml runs it by name:

    AURORA_UPDATER=<directory> python3 -m pytest tests/aurora_updater/bootbin.py

What no test here can show: that a Mac boots the file, the trial boot in aura,
and the mount of the real ESP.
"""
import atexit
import importlib.util
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
FRONT = REPO / "build_scripts/asahi/aurora-bootbin/aurora_bootbin.py"
INSTALL = REPO / "build_scripts/asahi/install-aurora-bootbin.sh"
PACKAGES = os.environ["AURORA_UPDATER"]

TARGET = "esp/m1n1/boot.bin"
KERNEL_OLD = "7.3.0-93.fc45.aurora.aarch64"
KERNEL_NEW = "7.3.0-94.fc45.aurora.aarch64"
# Arch's release does not say "aurora"; its pkgbase file does.
ARCH_KERNELS = {KERNEL_OLD: "7.3.0-1-99-ARCH", KERNEL_NEW: "7.3.0-1-100-ARCH"}
# An ostree deployment is a directory <checksum>.<serial>. A composefs one is
# named after the sha512 fs-verity digest of its EROFS image.
NAMES = {
    "ostree": {"rollback": "a" * 64 + ".0", "booted": "b" * 64 + ".0", "staged": "c" * 64 + ".0"},
    "composefs": {"rollback": "a" * 128, "booted": "b" * 128, "staged": "c" * 128},
}

# mount and umount for the composefs runs. The overlay puts the tree of the
# image that the erofs mount named on the target; umount empties the target.
MOUNT = """#!/bin/sh
for a; do target=$a; done
echo "$@" >>"$FAKE_LOG"
case "$2" in
erofs) cp "$5" "$target/.image" ;;
overlay) lower=${5##*lowerdir=}; lower=${lower%%::*}
    cp -a "$FAKE_TREES/$(cat "$lower/.image")/." "$target/" ;;
*) exit 1 ;;
esac
"""
UMOUNT = """#!/bin/sh
for a; do target=$a; done
case "$target" in */aurora-images.*/*) find "$target" -mindepth 1 -delete ;; *) exit 1 ;; esac
"""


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
    """A scratch root: two bootc deployments, the booted /usr and an ESP."""

    def __init__(self, root, family, backend="ostree"):
        self.root = root.resolve()
        self.backend = backend
        self.family = family
        self.names = NAMES[backend]
        self.libexec = Path(PACKAGES).resolve() / family / "usr/libexec/aurora"
        self.stubs = self.root.parent / "mount-stubs"
        (self.root / "run").mkdir(parents=True)
        if backend == "ostree":
            self.write("run/ostree-booted", b"")
        else:
            self.stubs.mkdir()
            for name, body in (("mount", MOUNT), ("umount", UMOUNT)):
                (self.stubs / name).write_text(body)
                (self.stubs / name).chmod(0o755)
            self.write("sysroot/composefs/objects/.keep", b"")
        self.write("proc/device-tree/compatible", b"apple,j313\0apple,t8103\0apple,arm-platform\0")
        self.deploy("rollback", KERNEL_OLD, "trees-old")
        self.deploy("booted", KERNEL_NEW, "trees-new")
        self.boot("booted")
        self.boot_chain("1.0.0b22")
        self.write(TARGET, aura("1.0.0b21") + b"previous Stage 2")
        # What bootc writes. Aurora reads `version` as a kernel release.
        for index in (1, 2):
            self.write(f"boot/loader/entries/bootc-{index}.conf", f"version {index}\nlinux /boot/k{index}\n".encode())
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

    def deployment(self, role):
        """The directory that holds the files of a deployment."""
        name = self.names[role]
        if self.backend == "ostree":
            return self.root / "sysroot/ostree/deploy/default/deploy" / name
        return self.root.parent / "image-trees" / name

    def release(self, kernel):
        return ARCH_KERNELS.get(kernel, kernel) if self.family == "arch" else kernel

    def modules(self, role, kernel):
        return self.deployment(role) / f"usr/lib/modules/{self.release(kernel)}"

    def dtbs(self, role, kernel):
        return self.modules(role, kernel) / ("dtbs" if self.family == "arch" else "dtb")

    def device_tree(self, role, kernel):
        flat = self.dtbs(role, kernel)
        return (flat if self.family == "arch" else flat / "apple") / "t8103-j313.dtb"

    def deploy(self, role, kernel, marker):
        name = self.names[role]
        modules = self.modules(role, kernel)
        self.device_tree(role, kernel).parent.mkdir(parents=True)
        (modules / "vmlinuz").write_bytes(b"kernel " + kernel.encode())
        self.device_tree(role, kernel).write_bytes(dtb(marker))
        if self.family == "arch":
            (modules / "pkgbase").write_text("linux-aurora\n")
        if self.backend == "composefs":
            self.write(f"sysroot/state/deploy/{name}/{name}.origin", b"[origin]\n")
            obj = self.write(f"sysroot/composefs/objects/{name[:2]}/{name[2:]}", name.encode())
            image = self.root / "sysroot/composefs/images" / name
            image.parent.mkdir(parents=True, exist_ok=True)
            image.symlink_to(os.path.relpath(obj, image.parent))

    def boot(self, role, insecure="?"):
        name = self.names[role]
        if self.backend == "composefs":
            self.write("proc/cmdline", f"composefs.digest={insecure}v1-sha512-12:{name} rw\n".encode())
            self.write("proc/self/mountinfo",
                       f"30 1 0:28 / / ro,relatime shared:1 - overlay composefs:{name} ro\n".encode())
            return
        link = self.root / "sysroot/ostree/boot.1/default" / name[:4] / "0"
        link.parent.mkdir(parents=True, exist_ok=True)
        if not link.is_symlink():
            link.symlink_to(f"../../../deploy/default/deploy/{name}")
        self.write("proc/cmdline", f"root=UUID=x rw ostree=/ostree/boot.1/default/{name[:4]}/0\n".encode())

    def mounts(self):
        log = self.stubs / "log"
        return log.read_text().splitlines() if log.is_file() else []

    def boot_chain(self, version):
        """The aura and U-Boot of the booted /usr."""
        self.write("usr/lib/aurora-boot/aura.bin", aura(version))
        self.write("usr/lib/aurora-boot/u-boot-nodtb.bin", b"u-boot " + version.encode())

    def environment(self):
        values = {"AURORA_BOOTCHAIN_DIR": str(self.libexec)}
        if self.backend == "composefs":
            values |= {"PATH": f"{self.stubs}:{os.environ['PATH']}", "FAKE_LOG": str(self.stubs / "log"),
                       "FAKE_TREES": str(self.root.parent / "image-trees")}
        return values

    def run(self, capsys, *argv):
        spec = importlib.util.spec_from_file_location("aurora_bootbin", FRONT)
        module = importlib.util.module_from_spec(spec)
        with pytest.MonkeyPatch.context() as patch, ExitHooks(patch) as hooks:
            for name, value in self.environment().items():
                patch.setenv(name, value)
            spec.loader.exec_module(module)
            code = module.main(list(argv), root=self.root, env=dict(self.env))
            hooks.run()
        # Nothing stays mounted, and no mount directory stays behind.
        assert list((self.root / "run").glob("aurora-images.*")) == []
        captured = capsys.readouterr()
        return code, captured.out + captured.err

    def leftovers(self):
        return sorted(p.name for p in (self.root / "esp/m1n1").iterdir()
                      if p.name not in ("boot.bin", "boot.bin.old"))


class ExitHooks:
    """Run what the front registers with atexit at the end of each run, not of pytest."""

    def __init__(self, patch):
        self.hooks = []
        patch.setattr(atexit, "register", lambda hook, *a, **k: self.hooks.append((hook, a, k)))

    def run(self):
        while self.hooks:
            hook, args, kwargs = self.hooks.pop()
            hook(*args, **kwargs)

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.run()


@pytest.fixture(params=["fedora", "debian", "arch"])
def family(request):
    return request.param


@pytest.fixture(params=["ostree", "composefs"])
def backend(request):
    return request.param


@pytest.fixture
def mac(family, backend, tmp_path):
    return Mac(tmp_path / "root", family, backend)


def assert_refused(mac, capsys, *argv):
    before = mac.read() if (mac.root / TARGET).is_file() else None
    code, output = mac.run(capsys, *argv)
    assert code != 0, output
    if before is not None:
        assert mac.read() == before
    assert mac.leftovers() == []
    return output


def test_aurora_alone_does_not_read_a_bootc_system(mac, capsys, monkeypatch):
    """The gap this closes. If this fails, Aurora reads bootc and our front can go."""
    (mac.root / "run/ostree-booted").unlink(missing_ok=True)
    (mac.root / "proc/cmdline").write_text("root=UUID=x rw\n")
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
    mac.boot("rollback")
    code, output = mac.run(capsys)
    assert code == 0, output
    assert dtb("trees-old") in mac.read()


def test_rollback_to_an_older_aura_keeps_the_newer_boot_bin(mac, capsys):
    assert mac.run(capsys)[0] == 0
    written = mac.read()
    # After the reboot the newer Stage 2 runs, under the older deployment.
    mac.write("proc/device-tree/chosen/aurora,aura-stage2-version", b"1.0.0b22\0")
    mac.boot("rollback")
    mac.boot_chain("1.0.0b20")
    code, output = mac.run(capsys)
    assert code == 0, output
    assert mac.read() == written
    assert "older than the running Stage 2" in output


@pytest.mark.parametrize("newer", ["booted", "rollback"])
def test_different_dt_abi_generations_keep_stage2(mac, capsys, newer):
    kernel = KERNEL_NEW if newer == "booted" else KERNEL_OLD
    (mac.modules(newer, kernel) / "dtb-abi").write_text("2\n")
    assert "generation 2" in assert_refused(mac, capsys)


def test_a_staged_deployment_is_checked_too(mac, capsys):
    mac.deploy("staged", "7.4.0-1.fc45.aurora.aarch64", "trees-staged")
    modules = mac.modules("staged", "7.4.0-1.fc45.aurora.aarch64")
    (modules / "dtb-abi").write_text("2\n")
    assert_refused(mac, capsys)


def test_two_deployments_with_one_kernel_release_are_both_checked(mac, capsys):
    shutil.rmtree(mac.deployment("rollback"))
    if mac.backend == "composefs":
        (mac.root / "sysroot/composefs/images" / mac.names["rollback"]).unlink()
    mac.deploy("rollback", KERNEL_NEW, "trees-other")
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
    modules = mac.modules("rollback", KERNEL_OLD)
    (modules / "pkgbase").unlink(missing_ok=True)
    modules.rename(modules.with_name("6.19.0-asahi+16k"))


def break_no_kernel(mac):
    (mac.modules("rollback", KERNEL_OLD) / "vmlinuz").unlink()


def break_no_dtbs(mac):
    shutil.rmtree(mac.dtbs("rollback", KERNEL_OLD))


def break_corrupt_dtb(mac):
    mac.device_tree("booted", KERNEL_NEW).write_bytes(b"junk")


def break_booted_unknown(mac):
    if mac.backend == "composefs":
        mac.write("proc/cmdline", f"composefs={'d' * 128}\n".encode())
    else:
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


@pytest.fixture
def composefs(family, tmp_path):
    return Mac(tmp_path / "root", family, "composefs")


@pytest.mark.parametrize("karg", ["composefs={}", "composefs=?{}", "composefs.digest=v1-sha512-12:{}",
                                  "composefs.digest=?v2-sha512-12:{}"])
def test_every_composefs_karg_names_the_booted_deployment(composefs, capsys, karg):
    composefs.write("proc/cmdline", (karg.format(composefs.names["booted"]) + " rw\n").encode())
    code, output = composefs.run(capsys)
    assert code == 0, output
    assert dtb("trees-new") in composefs.read()


def test_fsverity_is_required_unless_the_command_line_waives_it(composefs, capsys):
    composefs.boot("booted", insecure="")
    assert composefs.run(capsys)[0] == 0
    strict = [line for line in composefs.mounts() if line.startswith("-t overlay")]
    assert len(strict) == 2 and all("verity=require" in line and "ro," in line for line in strict)


def test_a_transient_root_is_still_identified(composefs, capsys):
    name = composefs.names["booted"]
    composefs.write("proc/self/mountinfo",
                    f"30 1 0:28 / / rw shared:1 - overlay transient:composefs={name} rw\n".encode())
    code, output = composefs.run(capsys)
    assert code == 0, output


def break_soft_reboot(mac):
    # The kernel still has the command line of the deployment it booted.
    boot = mac.names["rollback"]
    mac.write("proc/cmdline", f"composefs={boot}\n".encode())


def break_other_root(mac):
    mac.write("proc/self/mountinfo", b"30 1 8:3 / / rw shared:1 - ext4 /dev/nvme0n1p3 rw\n")


def break_missing_origin(mac):
    name = mac.names["rollback"]
    (mac.root / f"sysroot/state/deploy/{name}/{name}.origin").unlink()


def break_missing_image(mac):
    (mac.root / "sysroot/composefs/images" / mac.names["rollback"]).unlink()


def break_unknown_state_entry(mac):
    mac.write("sysroot/state/deploy/half-written/x", b"")


def break_no_state(mac):
    shutil.rmtree(mac.root / "sysroot/state")


def break_unknown_staged(mac):
    mac.write("run/composefs/staged-deployment", json.dumps({"depl_id": mac.names["staged"]}).encode())


def break_unreadable_staged(mac):
    mac.write("run/composefs/staged-deployment", b"{")


def break_mount(mac):
    (mac.stubs / "mount").write_text("#!/bin/sh\necho 'wrong fs type' >&2\nexit 32\n")


def break_second_mount(mac):
    """The first image mounts, the next does not: the first must be unmounted."""
    stub = mac.stubs / "mount"
    stub.write_text(MOUNT.replace('case "$2" in', f'[ ! -s "$FAKE_LOG.full" ] || exit 32\ncase "$2" in')
                    .replace('cp -a "$FAKE_TREES', 'echo x >"$FAKE_LOG.full"; cp -a "$FAKE_TREES'))


@pytest.mark.parametrize("breakage", [
    break_soft_reboot, break_other_root, break_missing_origin, break_missing_image,
    break_unknown_state_entry, break_no_state, break_unknown_staged, break_unreadable_staged,
    break_mount, break_second_mount,
])
def test_a_composefs_system_it_cannot_read_changes_nothing(composefs, capsys, breakage):
    breakage(composefs)
    assert_refused(composefs, capsys)


def test_a_failed_write_leaves_the_working_file(mac, capsys, monkeypatch):
    real = os.replace

    def full(source, destination, *args, **kwargs):
        if str(destination) == str(mac.root / TARGET):
            raise OSError(28, "No space left on device")
        return real(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", full)
    assert_refused(mac, capsys)


def arm_trial(mac, capsys, tmp_path, monkeypatch, esp="esp"):
    """Arm a trial as an ordinary boot does, then boot it. Returns the candidate."""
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
    assert Path(mac.env["ESP_DEVICE"]).exists(), "aura-try needs a block device node to name as the ESP"
    mac.write("proc/device-tree/chosen/aura,stage1-version", b"1.0.0b8\0")
    mac.write("sys/kernel/debug/devices_deferred", b"")
    target = f"{esp}/m1n1/boot.bin"
    previous = mac.read(target)

    code, output = mac.run(capsys)
    assert code == 0, output
    assert mac.read(target) == previous
    assert mac.read(f"{esp}/aura-try") == b"armed\nm1n1/boot.bin.next\n"
    candidate = mac.read(target + ".next")
    assert dtb("trees-new") in candidate

    # aura spends the marker and starts the candidate.
    mac.write(f"{esp}/aura-try", b"spent\nm1n1/boot.bin.next\n")
    mac.write("proc/device-tree/chosen/aurora,trial", b"m1n1/boot.bin.next\0")
    return candidate


def test_trial_is_staged_and_then_committed(mac, capsys, tmp_path, monkeypatch):
    """A Stage 1 from aura 1.0.0b4 on tries a new Stage 2 once before it replaces the old one."""
    previous = mac.read()
    candidate = arm_trial(mac, capsys, tmp_path, monkeypatch)
    code, output = mac.run(capsys, "--commit")
    assert code == 0, output
    assert mac.read() == candidate
    assert mac.read(TARGET + ".prev") == previous
    assert not (mac.root / "esp/aura-try").exists()
    assert "/sysroot" in (tmp_path / "findmnt.log").read_text()


def test_a_trial_is_not_committed_over_a_newer_generation(mac, capsys, tmp_path, monkeypatch):
    previous = mac.read()
    candidate = arm_trial(mac, capsys, tmp_path, monkeypatch)
    # Staged after the trial was armed, before its commit.
    mac.deploy("staged", "7.4.0-1.fc45.aurora.aarch64", "trees-staged")
    (mac.deployment("staged") / "usr/lib/modules/7.4.0-1.fc45.aurora.aarch64/dtb-abi").write_text("2\n")
    code, output = mac.run(capsys, "--commit")
    assert code != 0, output
    assert "generation 2" in output
    assert mac.read() == previous
    assert mac.read(TARGET + ".next") == candidate
    assert not (mac.root / (TARGET + ".prev")).exists()


def test_an_esp_mounted_at_boot_is_the_real_one(mac, capsys, tmp_path, monkeypatch):
    previous = mac.read()
    mac.write("boot/m1n1/boot.bin", previous)
    mac.env |= {"ESP_ROOT": "/boot", "TARGET": "/boot/m1n1/boot.bin"}
    candidate = arm_trial(mac, capsys, tmp_path, monkeypatch, esp="boot")
    assert dtb("trees-new") in candidate
    # The DTB copies still go to scratch, never to the ESP.
    assert sorted(p.name for p in (mac.root / "boot").iterdir()) == ["aura-try", "loader", "m1n1"]


def test_the_packaged_command_uses_the_front(tmp_path, capsys, family, backend):
    """install-aurora-bootbin.sh on the real package, then the real update-aura."""
    config = "etc/sysconfig/update-aura" if family == "fedora" else "etc/default/update-aura"
    mac = Mac(tmp_path / "root", family, backend)
    image = tmp_path / "image"
    shutil.copytree(Path(PACKAGES) / family, image, symlinks=True)
    command = image / "usr/bin/update-aura"
    for _ in range(2):
        subprocess.run(["bash", str(INSTALL)], env={**os.environ, "DESTDIR": str(image)}, check=True)
    assert (image / config).read_text().count("aurora-bootbin") == 1
    if family == "fedora":
        repair = image / "usr/lib/systemd/system/aurora-kernel-install-repair.service.d/50-tunaos-bootbin.conf"
        for condition in ("!/run/ostree-booted", "!composefs", "!composefs.digest"):
            assert condition in repair.read_text()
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
        **mac.environment(), "TARGET": "/" + TARGET,
        "PATH": f"{stubs}:{mac.environment().get('PATH', os.environ['PATH'])}",
        "M1N1": "/usr/lib/aurora-boot/aura.bin", "AURA": "/usr/lib/aurora-boot/aura.bin",
        "U_BOOT": "/usr/lib/aurora-boot/u-boot-nodtb.bin", "CONFIG": "/etc/aura.conf",
    }
    run = subprocess.run(["bash", str(command)], env=env, capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
    assert dtb("trees-new") in mac.read()
